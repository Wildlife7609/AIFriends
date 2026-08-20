import os
import io
import wave
import re
import logging
from typing import Optional, Tuple
from google import genai
from google.genai import types

tts_logger = logging.getLogger('chat')

# 模块级单例客户端，避免每次请求重新建立连接
_gemini_client: Optional[genai.Client] = None

def _get_gemini_client() -> genai.Client:
    global _gemini_client
    if _gemini_client is None:
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not configured in .env file.")
        _gemini_client = genai.Client(api_key=api_key)
    return _gemini_client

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

class StreamingTTSFilter:
    """
    A stateful streaming filter to clean text character-by-character for TTS.
    Filters out:
    - *...* (asterisk action descriptions)
    - （...） (Chinese parenthesized translation/actions)
    - (...) (English parenthesized translation/actions)
    - [...] (Brackets, keeping only valid Gemini tags like [laughs])
    
    Includes automatic resets for unclosed tags to prevent infinite swallowing.
    """
    def __init__(self):
        self.in_asterisk = False
        self.in_parenthesis_zh = False
        self.in_parenthesis_en = False
        self.in_bracket = False
        self.bracket_buffer = []
        
        # Keep track of characters processed in an ignored state to reset unclosed tags
        self.asterisk_char_count = 0
        self.parenthesis_zh_char_count = 0
        self.parenthesis_en_char_count = 0

    def filter_chunk(self, text: str) -> str:
        filtered_chars = []
        valid_tags = {'sighs', 'laughs', 'whispers', 'screams', 'cries', 'groans', 'amazed', 
        'crying', 'curious', 'excited', 'gasp', 'giggles', 'mischievously', 'panicked', 
        'sarcastic', 'serious', 'shouting', 'tired', 'trembling'}
        
        for ch in text:
            # Heuristic auto-resets: if we've consumed >120 chars inside an unclosed tag block,
            # assume the LLM forgot to close it and force-reset the state.
            if self.in_asterisk and self.asterisk_char_count > 120:
                self.in_asterisk = False
                self.asterisk_char_count = 0
            if self.in_parenthesis_zh and self.parenthesis_zh_char_count > 120:
                self.in_parenthesis_zh = False
                self.parenthesis_zh_char_count = 0
            if self.in_parenthesis_en and self.parenthesis_en_char_count > 120:
                self.in_parenthesis_en = False
                self.parenthesis_en_char_count = 0

            if ch == '*':
                self.in_asterisk = not self.in_asterisk
                self.asterisk_char_count = 0
                continue
            elif ch == '（':
                self.in_parenthesis_zh = True
                self.parenthesis_zh_char_count = 0
                continue
            elif ch == '）':
                self.in_parenthesis_zh = False
                self.parenthesis_zh_char_count = 0
                continue
            elif ch == '(':
                self.in_parenthesis_en = True
                self.parenthesis_en_char_count = 0
                continue
            elif ch == ')':
                self.in_parenthesis_en = False
                self.parenthesis_en_char_count = 0
                continue
            elif ch == '[':
                self.in_bracket = True
                self.bracket_buffer = []
                continue
            elif ch == ']':
                if self.in_bracket:
                    self.in_bracket = False
                    tag = ''.join(self.bracket_buffer).lower().strip()
                    if tag in valid_tags:
                        filtered_chars.extend(['[', tag, ']'])
                continue
            
            if self.in_bracket:
                self.bracket_buffer.append(ch)
                continue
                
            # Accumulate char counts if currently ignoring
            if self.in_asterisk:
                self.asterisk_char_count += 1
            if self.in_parenthesis_zh:
                self.parenthesis_zh_char_count += 1
            if self.in_parenthesis_en:
                self.parenthesis_en_char_count += 1

            if (self.in_asterisk or 
                self.in_parenthesis_zh or 
                self.in_parenthesis_en):
                continue
                
            filtered_chars.append(ch)
            
        return ''.join(filtered_chars)

def clean_text_for_tts(text: str, provider: str = "gemini") -> str:
    """
    Filter out action descriptions in brackets/parentheses and asterisks.
    Keep brackets for gemini if provider is "gemini", otherwise filter them.
    """
    if not text:
        return ""
    # 无论何种音色，均清除 (动作描述) 和 *动作描述*
    text = re.sub(r'（[^）]*）', '', text)
    text = re.sub(r'\([^)]*\)', '', text)
    text = re.sub(r'\*[^*]*\*', '', text)
    
    # 仅保留 gemini 官方支持的情绪标签
    if provider == "gemini":
        def keep_valid_tags(match):
            tag_content = match.group(1).lower().strip()
            valid_tags = {'sighs', 'laughs', 'whispers', 'screams', 'cries', 'groans', 'amazed',
             'crying', 'curious', 'excited', 'gasp', 'giggles', 'mischievously', 'panicked', 
             'sarcastic', 'serious', 'shouting', 'tired', 'trembling'}
            if tag_content in valid_tags:
                return match.group(0)
            return ""
        text = re.sub(r'\[([^\]]+)\]', keep_valid_tags, text)
    else:
        text = re.sub(r'\[[^\]]*\]', '', text)
        
    text = re.sub(r'\s+', ' ', text).strip()
    
    # 净化尾部省略号，防止 TTS API 报错
    text = re.sub(r'\.{2,}$', '。', text)
    text = re.sub(r'…+$', '。', text)
    
    # Check if there is at least one letter, number, or CJK character (verbal content)
    # excluding the Gemini emotion tags
    text_no_tags = re.sub(r'\[[^\]]+\]', '', text)
    if not re.search(r'[a-zA-Z0-9\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff]', text_no_tags):
        return ""
        
    return text.strip()

def call_google_tts(text: str, voice_name: Optional[str] = None, tts_config: Optional[dict] = None) -> bytes:
    """
    Call Gemini TTS API using GenAI SDK.
    Returns standard WAV bytes.
    """
    gemini_voice = "Aoede"
    if voice_name:
        valid_voices = {v.lower(): v for v in [
            "Zephyr", "Puck", "Charon", "Kore", "Fenrir", "Leda", "Orus", "Aoede", "Callirrhoe",
            "Autonoe", "Enceladus", "Iapetus", "Umbriel", "Algieba", "Despina", "Erinome",
            "Algenib", "Rasalgethi", "Laomedeia", "Achernar", "Alnilam", "Schedar", "Gacrux",
            "Pulcherrima", "Achird", "Zubenelgenubi", "Vindemiatrix", "Sadachbia", "Sadaltager", "Sulafat"
        ]}
        voice_clean = voice_name.strip().split(":")[-1].lower()
        if voice_clean in valid_voices:
            gemini_voice = valid_voices[voice_clean]

    client = _get_gemini_client()

    if tts_config:
        traits = {
            "Style": tts_config.get('style'),
            "Pacing": tts_config.get('pace'),
            "Accent": tts_config.get('accent'),
        }
        # Filter out empty, None, or 'normal' values to keep prompt clean
        active_traits = {
            k: v for k, v in traits.items()
            if v and str(v).strip().lower() not in ('none', 'null', 'normal', '')
        }
        if active_traits:
            note = "\n\n".join(f"{k}: {v}" for k, v in active_traits.items())
            director_note = f"### DIRECTOR'S NOTES\n\n{note}\n\n"
        else:
            director_note = ""
        prompt_content = director_note + text
    else:
        prompt_content = text

    tts_logger.info("\n📡 [TTS API SEND] voice=%s\n    prompt=%r", gemini_voice, prompt_content)

    try:
        response = client.models.generate_content(
            model='gemini-3.1-flash-tts-preview',
            contents=prompt_content,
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
        
        audio_bytes = None
        if response.candidates:
            for candidate in response.candidates:
                if candidate.content and candidate.content.parts:
                    for part in candidate.content.parts:
                        if part.inline_data and part.inline_data.data:  # 同时检查 data 非 None
                            audio_bytes = part.inline_data.data
                            break
                            
        if not audio_bytes:
            raise Exception("No audio data returned from Gemini TTS API (candidates empty or no audio)")
            
    except Exception as ex:
        if tts_config:
            tts_logger.warning(
                "\n⚠️ [TTS FALLBACK] Failed/Blocked with traits: %s. Error: %s.\nRetrying without style notes on text: %r",
                tts_config, ex, text
            )
            return call_google_tts(text, voice_name=voice_name, tts_config=None)
        
        candidates = getattr(response, 'candidates', None) or [] if 'response' in locals() else []
        diag_lines = [f"  candidates count: {len(candidates)}"]
        for i, c in enumerate(candidates):
            finish_reason = getattr(c, 'finish_reason', 'N/A')
            safety = getattr(c, 'safety_ratings', [])
            content = getattr(c, 'content', None)
            parts = getattr(content, 'parts', []) or [] if content else []
            parts_info = []
            for p in parts:
                p_text = getattr(p, 'text', None)
                p_type = type(p.inline_data).__name__ if getattr(p, 'inline_data', None) else None
                parts_info.append((p_text, p_type))
            diag_lines.append(f"  candidate[{i}]: finish_reason={finish_reason}  safety={safety}  parts={parts_info}")
        diag = '\n'.join(diag_lines)
        tts_logger.error(
            "\n❌ [TTS API NO AUDIO] voice=%s  text=%r\n%s",
            gemini_voice, prompt_content, diag
        )
        raise ex

    return pcm_to_wav(audio_bytes, sample_rate=24000)


def synthesize_audio(
    text: str,
    voice_id: Optional[str] = None,
    gender: Optional[str] = 'female',
    friend = None,
    character = None,
    tts_config: Optional[dict] = None,
) -> Tuple[bytes, str]:
    """
    Synthesize speech using Gemini TTS.
    Returns a tuple: (audio_bytes, format_extension)
    format_extension is always "wav".

    tts_config: optional override (e.g. from audition request).
                Falls back to friend.tts_config → character.tts_preset → defaults.
    """
    # Strip provider prefix if present (e.g. "gemini:Aoede" → "Aoede")
    actual_voice = voice_id
    if voice_id and ":" in voice_id:
        actual_voice = voice_id.split(":", 1)[1]

    # Clean text for Gemini TTS (preserve supported emotion tags)
    clean_text = clean_text_for_tts(text, provider="gemini")
    tts_logger.info("\n🔤 [TTS 清理后] raw=%r  →  clean=%r", text, clean_text)
    if not clean_text:
        tts_logger.warning("\n⚠️ [TTS] 清理后为空，跳过该段文本")
        return b"", "wav"

    voice = actual_voice or ("Charon" if gender == "male" else "Aoede")

    # Resolve TTS style config: explicit override > character.tts_preset > friend.tts_config > defaults
    if tts_config is None:
        raw_config = {}
        if character and hasattr(character, 'tts_preset') and character.tts_preset:
            raw_config = character.tts_preset
        elif friend and hasattr(friend, 'tts_config') and friend.tts_config:
            raw_config = friend.tts_config
        tts_config = raw_config

    resolved_config = {
        "style": tts_config.get("style") or "",
        "pace": tts_config.get("pace") or "",
        "accent": tts_config.get("accent") or "",
    }

    return call_google_tts(clean_text, voice, tts_config=resolved_config), "wav"


def call_google_tts_stream(text: str, voice_name: Optional[str] = None, tts_config: Optional[dict] = None):
    """
    Call Gemini TTS API using GenAI SDK's generate_content_stream.
    Yields raw PCM chunks as they are generated.
    """
    gemini_voice = "Aoede"
    if voice_name:
        valid_voices = {v.lower(): v for v in [
            "Zephyr", "Puck", "Charon", "Kore", "Fenrir", "Leda", "Orus", "Aoede", "Callirrhoe",
            "Autonoe", "Enceladus", "Iapetus", "Umbriel", "Algieba", "Despina", "Erinome",
            "Algenib", "Rasalgethi", "Laomedeia", "Achernar", "Alnilam", "Schedar", "Gacrux",
            "Pulcherrima", "Achird", "Zubenelgenubi", "Vindemiatrix", "Sadachbia", "Sadaltager", "Sulafat"
        ]}
        voice_clean = voice_name.strip().split(":")[-1].lower()
        if voice_clean in valid_voices:
            gemini_voice = valid_voices[voice_clean]

    client = _get_gemini_client()

    if tts_config:
        traits = {
            "Style": tts_config.get('style'),
            "Pacing": tts_config.get('pace'),
            "Accent": tts_config.get('accent'),
        }
        active_traits = {
            k: v for k, v in traits.items()
            if v and str(v).strip().lower() not in ('none', 'null', 'normal', '')
        }
        if active_traits:
            note = "\n\n".join(f"{k}: {v}" for k, v in active_traits.items())
            director_note = f"### DIRECTOR'S NOTES\n\n{note}\n\n"
        else:
            director_note = ""
        prompt_content = director_note + text
    else:
        prompt_content = text

    tts_logger.info("\n📡 [TTS STREAM API SEND] voice=%s\n    prompt=%r", gemini_voice, prompt_content)

    try:
        response_stream = client.models.generate_content_stream(
            model='gemini-3.1-flash-tts-preview',
            contents=prompt_content,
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

        has_audio = False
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
        if tts_config:
            tts_logger.warning(
                "\n⚠️ [TTS STREAM FALLBACK] Failed/Blocked with traits: %s. Error: %s.\nRetrying without style notes on text: %r",
                tts_config, ex, text
            )
            yield from call_google_tts_stream(text, voice_name=voice_name, tts_config=None)
        else:
            tts_logger.error(
                "\n❌ [TTS STREAM API ERROR] voice=%s  text=%r\n%s",
                gemini_voice, prompt_content, ex
            )
            raise ex


def synthesize_audio_stream(
    text: str,
    voice_id: Optional[str] = None,
    gender: Optional[str] = 'female',
    friend = None,
    character = None,
    tts_config: Optional[dict] = None,
):
    """
    Synthesize speech using Gemini TTS streaming API.
    Yields (pcm_chunk_bytes, format_extension) where format_extension is 'pcm'.
    """
    actual_voice = voice_id
    if voice_id and ":" in voice_id:
        actual_voice = voice_id.split(":", 1)[1]

    clean_text = clean_text_for_tts(text, provider="gemini")
    tts_logger.info("\n🔤 [TTS 清理后 - Stream] raw=%r  →  clean=%r", text, clean_text)
    if not clean_text:
        tts_logger.warning("\n⚠️ [TTS] 清理后为空，跳过该段文本")
        return

    voice = actual_voice or ("Charon" if gender == "male" else "Aoede")

    if tts_config is None:
        raw_config = {}
        if character and hasattr(character, 'tts_preset') and character.tts_preset:
            raw_config = character.tts_preset
        elif friend and hasattr(friend, 'tts_config') and friend.tts_config:
            raw_config = friend.tts_config
        tts_config = raw_config

    resolved_config = {
        "style": tts_config.get("style") or "",
        "pace": tts_config.get("pace") or "",
        "accent": tts_config.get("accent") or "",
    }

    for pcm_chunk in call_google_tts_stream(clean_text, voice, tts_config=resolved_config):
        yield pcm_chunk, "pcm"

