"""
聊天流式响应（SSE）的协议与辅助组件。

所有推送给前端的事件都通过 sse_event() 构造，统一带 type 字段，清单如下：
    content             {"type": "content", "content": "..."}
    audio               {"type": "audio", "audio": "<base64>", "format": "pcm"}
    meta                {"type": "meta", "meta": {id, user_message, output, ...}}
    image_pending       {"type": "image_pending", "parent_message_id": 123}
    search_suggestions  {"type": "search_suggestions", "html": "..."}
    warning             {"type": "warning", "msg": "...", "code": "..."}
    error               {"type": "error", "msg": "...", "code": "..."}
流结束时固定发一条 SSE_DONE（"data: [DONE]\\n\\n"）。前端对应解析在 InputField.vue。
"""
import base64
import json
import logging
import time
import uuid

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

from web.models.friend import Message, MessageStatus
from web.services import photo_service
from web.utils.ai_models import CHAT_MODEL
from web.utils.gemini_key import classify_gemini_error
from web.services.tts_service import pcm_to_wav, synthesize_audio_stream

logger = logging.getLogger('chat')

SSE_DONE = "data: [DONE]\n\n"


def sse_event(event_type: str, **payload) -> str:
    return f"data: {json.dumps({'type': event_type, **payload}, ensure_ascii=False)}\n\n"


class TextChunkCleaner:
    """从 LangChain 的消息块里提取纯文本，并按花括号深度剥除偶发泄露的 JSON tool call 片段。"""

    def __init__(self):
        self._brace_depth = 0

    def feed(self, raw_content) -> str:
        text = self._extract_text(raw_content)
        if not text:
            return ''
        out = []
        for ch in text:
            if ch == '{':
                self._brace_depth += 1
            elif ch == '}':
                self._brace_depth = max(0, self._brace_depth - 1)
            elif self._brace_depth == 0:
                out.append(ch)
        return ''.join(out)

    @staticmethod
    def _extract_text(raw_content) -> str:
        if not raw_content:
            return ''
        if isinstance(raw_content, str):
            return raw_content
        if isinstance(raw_content, list):
            parts = []
            for part in raw_content:
                if isinstance(part, dict):
                    parts.append(part.get('text', ''))
                elif hasattr(part, 'text'):
                    parts.append(part.text)
                elif isinstance(part, str):
                    parts.append(part)
            return ''.join(parts)
        return ''


class UsageAccumulator:
    """汇总流式响应里每个模型消耗的 token 数。"""

    def __init__(self):
        self.total: dict[str, int] = {}
        self.by_model: dict[str, dict[str, int]] = {}

    def record(self, msg) -> None:
        usage = getattr(msg, 'usage_metadata', None)
        if not usage:
            return
        model_name = CHAT_MODEL
        meta = getattr(msg, 'response_metadata', None)
        if isinstance(meta, dict):
            model_name = meta.get('model') or meta.get('model_name') or meta.get('model_version') or CHAT_MODEL

        in_tokens = usage.get('input_tokens', 0) if isinstance(usage, dict) else getattr(usage, 'input_tokens', 0)
        out_tokens = usage.get('output_tokens', 0) if isinstance(usage, dict) else getattr(usage, 'output_tokens', 0)
        if in_tokens <= 0 and out_tokens <= 0:
            return

        entry = self.by_model.setdefault(model_name, {'input': 0, 'output': 0})
        entry['input'] += in_tokens
        entry['output'] += out_tokens
        self.total['input_tokens'] = self.total.get('input_tokens', 0) + in_tokens
        self.total['output_tokens'] = self.total.get('output_tokens', 0) + out_tokens
        self.total['total_tokens'] = self.total['input_tokens'] + self.total['output_tokens']


def photo_events_for_turn(turn: Message, photo_ids: list[int]):
    """
    文字回复结束后检查本轮的照片状态：
    - 已经失败了（比如免费 Key 1 秒内被拒）：直接发 warning，前端不会闪一下"正在拍照"占位；
    - 还在生成或已经完成：发 image_pending，前端立刻轮询 check_image 拿图或等它完成。
    """
    if not photo_ids:
        return
    photo = Message.objects.filter(id=photo_ids[-1]).first()
    if not photo:
        return
    status, error_code, error_msg = photo_service.status_of(photo)
    if status == MessageStatus.FAILED:
        yield sse_event('warning', msg=error_msg, code=error_code)
    else:
        yield sse_event('image_pending', parent_message_id=turn.id)


def stream_voice_reply(turn: Message, text: str, character, api_key: str, *, t0: float, t_llm_done: float):
    """流式合成语音并推送 audio 事件；全部完成后把 WAV 存盘并挂到 turn 上，中途失败则只发 warning、不存半截文件。"""
    accumulated_pcm = bytearray()
    t_tts_start = time.monotonic()
    t_first_audio = None

    try:
        for pcm_chunk, _ in synthesize_audio_stream(
            text,
            voice_id=character.voice_id,
            gender=character.gender or 'female',
            character=character,
            api_key=api_key,
        ):
            if not pcm_chunk:
                continue
            if t_first_audio is None:
                t_first_audio = time.monotonic()
                logger.info(
                    "\n🔔 [首音频Chunk就绪] 自请求进入=%.2fs  自 LLM 结束=%.2fs",
                    t_first_audio - t0, t_first_audio - t_llm_done,
                )
            accumulated_pcm.extend(pcm_chunk)
            audio_b64 = base64.b64encode(pcm_chunk).decode('utf-8')
            yield sse_event('audio', audio=audio_b64, format='pcm')

        logger.info("\n✅ [TTS STREAM 结束] bytes=%d  耗时=%.2fs", len(accumulated_pcm), time.monotonic() - t_tts_start)
        if accumulated_pcm:
            wav_bytes = pcm_to_wav(bytes(accumulated_pcm), sample_rate=24000)
            relative_path = f"audio_replies/msg_{uuid.uuid4().hex}.wav"
            default_storage.save(relative_path, ContentFile(wav_bytes))
            turn.audio_file = relative_path
            turn.save(update_fields=['audio_file'])
    except Exception as e:
        logger.error("\n❌ [TTS STREAM ERROR] error=%s", e, exc_info=True)
        key_error = classify_gemini_error(e)
        reason = key_error.msg if key_error else "Something went wrong while generating it."
        code = key_error.code if key_error else 'tts_failed'
        # 已经播出一部分：不保存半截的语音，Play Voice 会重新生成整句
        notice = (
            'Voice cut off. Tap Play Voice to hear the whole reply.'
            if accumulated_pcm else f'No voice for this reply. {reason}'
        )
        yield sse_event('warning', msg=notice, code=code)


def build_meta_payload(turn: Message, usage: dict) -> dict:
    return {
        'id': turn.id,
        'user_message': turn.user_message,
        'output': turn.output,
        'message_type': turn.message_type,
        'create_time': turn.create_time.isoformat(),
        'audio_url': default_storage.url(turn.audio_file) if turn.audio_file else '',
        'usage': usage,
    }
