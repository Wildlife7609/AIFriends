import io
import wave
import re
import logging
from typing import Optional, Tuple
import httpx
from google.genai import types
from web.utils.ai_models import TTS_MODEL
from web.utils.gemini_key import gemini_client

tts_logger = logging.getLogger('chat')

# For a stream the client timeout limits the wait for the NEXT chunk, not the whole reply (checked 2026-10-20),
# so long replies are unaffected. Chunks normally arrive well under a second apart, and the slowest first chunk
# seen was ~8s; when Google stalls it otherwise takes ~60s to give up (504), with the Play Voice button waiting
TTS_STALL_TIMEOUT_SECONDS = 10

# Gemini 3.8 TTS 支持的行内声音标签（尖括号，如 <laugh>），从官方推荐列表中选出适合聊天的部分。
# 3.8 只有声音类标签，没有 [serious]、[curious] 这类语气标签；语气由 speech_metadata 的 style 控制
VALID_AUDIO_TAGS = frozenset({
    'laugh', 'chuckle', 'giggle', 'snicker', 'sigh', 'gasp', 'groan', 'whispers',
    'cry', 'sob', 'whimper', 'scream', 'shout', 'yawn', 'breath', 'exhales', 'phew', 'tsk',
    'short pause', 'long pause',
})

# 旧版（3.1）方括号标签 → 3.8 的尖括号标签。旧聊天记录点"播放"时会用 3.8 重新生成语音；
# 3.8 没有对应的语气标签（[serious] 等）直接去掉
LEGACY_TAG_MAP = {
    'laughs': 'laugh', 'giggles': 'giggle', 'sighs': 'sigh', 'gasp': 'gasp', 'groans': 'groan',
    'whispers': 'whispers', 'cries': 'cry', 'crying': 'cry', 'screams': 'scream', 'shouting': 'shout',
}

VALID_GEMINI_VOICES = {
    v.lower(): v for v in [
        "Zephyr", "Puck", "Charon", "Kore", "Fenrir", "Leda", "Orus", "Aoede", "Callirrhoe",
        "Autonoe", "Enceladus", "Iapetus", "Umbriel", "Algieba", "Despina", "Erinome",
        "Algenib", "Rasalgethi", "Laomedeia", "Achernar", "Alnilam", "Schedar", "Gacrux",
        "Pulcherrima", "Achird", "Zubenelgenubi", "Vindemiatrix", "Sadachbia", "Sadaltager", "Sulafat"
    ]
}

def pcm_to_wav(pcm_bytes: bytes, sample_rate: int = 24000) -> bytes:
    """
    Wrap raw PCM16 bytes in a WAV container.
    """
    wav_buf = io.BytesIO()
    with wave.open(wav_buf, "wb") as wav_file:
        wav_file.setnchannels(1)       # Mono
        wav_file.setsampwidth(2)        # 16-bit
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm_bytes)
    return wav_buf.getvalue()


def clean_text_for_tts(text: str) -> str:
    """
    Filter out action descriptions in brackets/parentheses and asterisks.
    Keep valid Gemini 3.8 audio tags (<laugh>), convert old [laughs]-style tags, drop all other tags.
    """
    if not text:
        return ""
    # 清除 (动作描述)、（全角动作描述）和 *动作描述*
    text = re.sub(r'（[^）]*）', '', text)
    text = re.sub(r'\([^)]*\)', '', text)
    text = re.sub(r'\*[^*]*\*', '', text)

    # 旧聊天记录里的 [laughs] 转成 <laugh>，其余方括号内容去掉
    def convert_legacy_tag(match):
        new_tag = LEGACY_TAG_MAP.get(match.group(1).lower().strip())
        return f"<{new_tag}>" if new_tag else ""
    text = re.sub(r'\[([^\]]+)\]', convert_legacy_tag, text)

    # 只保留 3.8 支持的声音标签（统一小写），其余尖括号内容去掉（TTS 会逐字朗读正文）
    def keep_valid_tag(match):
        tag = re.sub(r'\s+', ' ', match.group(1).lower().strip())
        return f"<{tag}>" if tag in VALID_AUDIO_TAGS else ""
    text = re.sub(r'<([^<>]+)>', keep_valid_tag, text)
        
    # ── 标点与省略号净化（彻底解决 Gemini TTS 遇到省略号直接截断停止朗读的问题）────
    # 1. 统一将所有形式的省略号（…… 或 ... 或 。。。 或 --）转为自然停顿逗号
    text = re.sub(r'…+', '，', text)
    text = re.sub(r'\.{2,}', '，', text)
    text = re.sub(r'。{2,}', '。', text)
    text = re.sub(r'[—–-]{2,}', '，', text)

    # 2. 清理连续重复的标点（如 "，，" -> "，", "，。" -> "。", "，！" -> "！"）
    text = re.sub(r'[，,]+', '，', text)
    text = re.sub(r'，([。！？!?])', r'\1', text)
    text = re.sub(r'([。！？!?])[。！？!?]+', r'\1', text)

    # 3. 清理首尾不自然的标点与多余空格
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'^[，,、\s]+', '', text)
    text = re.sub(r'[，,、\s]+$', '。', text)
    
    # Check if there is at least one letter, number, or CJK character (verbal content)
    # excluding the audio tags
    text_no_tags = re.sub(r'<[^<>]+>', '', text)
    if not re.search(r'[a-zA-Z0-9\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff]', text_no_tags):
        return ""
        
    return text.strip()


def build_tts_style(tts_config: Optional[dict]) -> str:
    """The character's voice preset as one style instruction, e.g. "warm and expressive; slow pace; British accent"."""
    if not tts_config:
        return ""
    def active(value):
        value = str(value or '').strip()
        return value if value.lower() not in ('none', 'null', 'normal', '') else ''
    parts = [
        active(tts_config.get('style')),
        f"{active(tts_config.get('pace'))} pace" if active(tts_config.get('pace')) else '',
        f"{active(tts_config.get('accent'))} accent" if active(tts_config.get('accent')) else '',
    ]
    return "; ".join(p for p in parts if p)


def call_google_tts_stream(text: str, voice_name: Optional[str] = None, tts_config: Optional[dict] = None, *, api_key: str):
    """
    Call Gemini 3.8 TTS with generate_content_stream and yield raw PCM chunks
    (24 kHz, 16-bit little-endian, mono) as they arrive.
    api_key is the Gemini key of the user the audio is generated for.
    """
    gemini_voice = "Aoede"
    if voice_name:
        voice_clean = voice_name.strip().split(":")[-1].lower()
        if voice_clean in VALID_GEMINI_VOICES:
            gemini_voice = VALID_GEMINI_VOICES[voice_clean]

    client = gemini_client(api_key, timeout_seconds=TTS_STALL_TIMEOUT_SECONDS)

    # 3.8 把正文逐字朗读，语气 / 语速 / 口音放在 speech_metadata.style 里（不再写在正文前的"导演备注"中）
    style = build_tts_style(tts_config)
    part = types.Part(text=text, speech_metadata=types.SpeechMetadata(style=style) if style else None)

    tts_logger.info("\n📡 [TTS STREAM API SEND] model=%s voice=%s style=%r\n    text=%r", TTS_MODEL, gemini_voice, style, text)

    has_audio = False
    try:
        response_stream = client.models.generate_content_stream(
            model=TTS_MODEL,
            contents=[types.Content(role='user', parts=[part])],
            config=types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=types.SpeechConfig(
                    voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(
                            voice_name=gemini_voice
                        )
                    )
                )
            )
        )

        for chunk in response_stream:
            if chunk.candidates:
                for candidate in chunk.candidates:
                    if candidate.content and candidate.content.parts:
                        for part in candidate.content.parts:
                            if part.inline_data and part.inline_data.data:
                                has_audio = True
                                yield part.inline_data.data

        if not has_audio:
            tts_logger.warning("No audio data returned in Gemini TTS stream.")

    except Exception as ex:
        # Retry without the style only when it failed before any audio (e.g. the style was refused).
        # Once part of the audio has gone out, a retry would start the whole line again in a different
        # voice, and the two would be played and saved back to back: fail instead, the caller warns the
        # user and keeps no partial file, and Play Voice synthesizes the whole line later.
        # A stall (timeout) has nothing to do with the style either, and retrying would double the wait
        if style and not has_audio and not isinstance(ex, httpx.TimeoutException):
            tts_logger.warning(
                "\n⚠️ [TTS STREAM FALLBACK] Failed/Blocked with style %r. Error: %s.\nRetrying without style on text: %r",
                style, ex, text
            )
            yield from call_google_tts_stream(text, voice_name=voice_name, tts_config=None, api_key=api_key)
        else:
            tts_logger.error(
                "\n❌ [TTS STREAM API ERROR] voice=%s  text=%r\n%s",
                gemini_voice, text, ex,
                exc_info=True
            )
            raise ex


def _resolve_tts_config(
    character = None,
    friend = None,
    tts_config: Optional[dict] = None,
) -> dict:
    """
    Resolve TTS style config:
    1. Explicit override (e.g. from audition request)
    2. Character preset (character.tts_preset or friend.character.tts_preset)
    3. Empty defaults
    """
    if tts_config is not None:
        raw_config = tts_config
    else:
        target_char = character or getattr(friend, 'character', None)
        raw_config = getattr(target_char, 'tts_preset', {}) if target_char else {}

    return {
        "style": raw_config.get("style") or "",
        "pace": raw_config.get("pace") or "",
        "accent": raw_config.get("accent") or "",
    }


def synthesize_audio_stream(
    text: str,
    voice_id: Optional[str] = None,
    gender: Optional[str] = 'female',
    friend = None,
    character = None,
    tts_config: Optional[dict] = None,
    *,
    api_key: str,
):
    """
    Synthesize speech using Gemini TTS streaming API.
    Yields (pcm_chunk_bytes, format_extension) where format_extension is 'pcm'.
    """
    clean_text = clean_text_for_tts(text)
    tts_logger.info("\n🔤 [TTS 清理后 - Stream] raw=%r  →  clean=%r", text, clean_text)
    if not clean_text:
        tts_logger.warning("\n⚠️ [TTS] 清理后为空，跳过该段文本")
        return

    voice = voice_id or ("Charon" if gender == "male" else "Aoede")
    resolved_config = _resolve_tts_config(character=character, friend=friend, tts_config=tts_config)

    for pcm_chunk in call_google_tts_stream(clean_text, voice, tts_config=resolved_config, api_key=api_key):
        yield pcm_chunk, "pcm"


def synthesize_audio(
    text: str,
    voice_id: Optional[str] = None,
    gender: Optional[str] = 'female',
    friend = None,
    character = None,
    tts_config: Optional[dict] = None,
    *,
    api_key: str,
) -> Tuple[bytes, str]:
    """
    Synthesize speech using Gemini TTS (accumulates stream chunks into a standard WAV).
    Returns a tuple: (audio_bytes, format_extension)
    format_extension is always "wav".
    """
    pcm_chunks = []
    for pcm_chunk, _ in synthesize_audio_stream(
        text=text,
        voice_id=voice_id,
        gender=gender,
        friend=friend,
        character=character,
        tts_config=tts_config,
        api_key=api_key,
    ):
        if pcm_chunk:
            pcm_chunks.append(pcm_chunk)

    if not pcm_chunks:
        return b"", "wav"

    return pcm_to_wav(b"".join(pcm_chunks), sample_rate=24000), "wav"
