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

# Default Voice Configuration Constants
DEFAULT_TTS_SCENE = "A quiet, intimate space late at night. The character is relaxed, leaning back, speaking directly to the user through a screen — close, personal, unhurried."
DEFAULT_TTS_STYLE = "Natural conversation, warm and expressive."
DEFAULT_TTS_PACE = "normal"
DEFAULT_TTS_ACCENT = "normal"
DEFAULT_TTS_BREATHINESS = "normal"
DEFAULT_TTS_EMOTIONAL_ARC = "starts calm, ends warmer"
DEFAULT_TTS_VOCAL_TEXTURE = "clear"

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
    
    # 仅保留 gemini 官方支持的情绪标签：[sighs], [laughs], [whispers], [screams], [cries], [groans]
    if provider == "gemini":
        def keep_valid_tags(match):
            tag_content = match.group(1).lower().strip()
            valid_tags = {'sighs', 'laughs', 'whispers', 'screams', 'cries', 'groans'}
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
    return text.strip()

def truncate_text_for_tts(text: str, max_len: int = 150) -> str:
    """
    Truncate text to max_len, searching backwards for the nearest punctuation (。！？.!?；;).
    If none is found, hard truncate and append "...".
    """
    if not text or len(text) <= max_len:
        return text
    
    sub_text = text[:max_len]
    punctuations = "。！？.!?；;"
    last_punc_idx = -1
    for char in punctuations:
        idx = sub_text.rfind(char)
        if idx > last_punc_idx:
            last_punc_idx = idx
            
    if last_punc_idx != -1:
        return sub_text[:last_punc_idx + 1]
    else:
        return sub_text + "..."



def call_google_tts(text: str, voice_name: Optional[str] = None, tts_config: Optional[dict] = None, preview: bool = False) -> bytes:
    """
    Call Gemini TTS API using GenAI SDK.
    Returns standard WAV bytes.
    preview=True 时跳过 Director's Note，减少 prompt 长度以提升响应速度。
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
    
    # preview 模式跳过 Director's Note，直接发送文本
    if not preview and tts_config:
        traits = {
            "Scene/Environment": tts_config.get('scene'),
            "Emotional/Speaking Style": tts_config.get('style'),
            "Pace/Speed": tts_config.get('pace'),
            "Accent": tts_config.get('accent'),
            "Breathiness": tts_config.get('breathiness'),
            "Emotional Arc": tts_config.get('emotional_arc'),
            "Vocal Texture": tts_config.get('vocal_texture'),
        }
        # Filter out empty, None, or 'normal' default settings to optimize prompt size and avoid model confusion
        active_traits = {
            k: v for k, v in traits.items()
            if v and str(v).strip().lower() not in ('none', 'null', 'normal', '')
        }
        if active_traits:
            note = ", ".join(f"{k}: {v}" for k, v in active_traits.items())
            director_note = f"[Director's note: speak using these vocal traits - {note}] "
        else:
            director_note = ""
        prompt_content = director_note + text
    else:
        prompt_content = text
    
    tts_logger.info("\n📡 [TTS API SEND] voice=%s  preview=%s\n    prompt=%r", gemini_voice, preview, prompt_content)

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
        # 详细诊断信息
        candidates = response.candidates or []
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
        raise Exception("No audio data returned from Gemini TTS API")
        
    return pcm_to_wav(audio_bytes, sample_rate=24000)

def call_siliconflow_tts(text: str, voice_name: Optional[str] = None) -> bytes:
    """
    Placeholder for future SiliconFlow CosyVoice integration.
    """
    raise NotImplementedError("SiliconFlow CosyVoice provider is not implemented yet.")

def synthesize_audio(
    text: str, 
    voice_id: Optional[str] = None, 
    gender: Optional[str] = 'female',
    friend = None,
    character = None
) -> Tuple[bytes, str]:
    """
    Main TTS router (Factory Pattern).
    Returns a tuple: (audio_bytes, format_extension)
    format_extension is either "mp3" or "wav".
    """
    # 1. Parse provider and actual voice name
    provider = None
    actual_voice = None
    
    if voice_id and ":" in voice_id:
        parts = voice_id.split(":", 1)
        provider = parts[0].lower()
        actual_voice = parts[1]
    
    if not provider:
        provider = os.environ.get("TTS_PROVIDER", "gemini").lower()
        actual_voice = voice_id
        
    # 2. Clean brackets and action descriptions based on provider
    clean_text = clean_text_for_tts(text, provider=provider)
    tts_logger.info("\n🔤 [TTS 清理后] raw=%r  →  clean=%r", text, clean_text)
    if not clean_text:
        tts_logger.warning("\n⚠️ [TTS] 清理后为空，跳过该段文本")
        return b"", "mp3"
        
    # 3. Route to the appropriate engine
    if provider == "gemini":
        voice = actual_voice or ("Charon" if gender == "male" else "Aoede")
        
        # Get voice configuration
        tts_config = {}
        if friend and hasattr(friend, 'tts_config') and friend.tts_config:
            tts_config = friend.tts_config
        elif character and hasattr(character, 'tts_preset') and character.tts_preset:
            tts_config = character.tts_preset
            
        resolved_config = {
            "scene": tts_config.get("scene") or DEFAULT_TTS_SCENE,
            "style": tts_config.get("style") or DEFAULT_TTS_STYLE,
            "pace": tts_config.get("pace") or DEFAULT_TTS_PACE,
            "accent": tts_config.get("accent") or DEFAULT_TTS_ACCENT,
            "breathiness": tts_config.get("breathiness") or DEFAULT_TTS_BREATHINESS,
            "emotional_arc": tts_config.get("emotional_arc") or DEFAULT_TTS_EMOTIONAL_ARC,
            "vocal_texture": tts_config.get("vocal_texture") or DEFAULT_TTS_VOCAL_TEXTURE,
        }
        
        # Marketplace 试听模式：无 friend/character，跳过 Director's Note 加快响应
        is_preview = (friend is None and character is None)
        return call_google_tts(clean_text, voice, tts_config=resolved_config, preview=is_preview), "wav"
        
    elif provider == "siliconflow":
        return call_siliconflow_tts(clean_text, actual_voice), "mp3"
        
    else:
        # Default to Gemini TTS
        voice = actual_voice or ("Charon" if gender == "male" else "Aoede")
        
        # Get voice configuration
        tts_config = {}
        if friend and hasattr(friend, 'tts_config') and friend.tts_config:
            tts_config = friend.tts_config
        elif character and hasattr(character, 'tts_preset') and character.tts_preset:
            tts_config = character.tts_preset
            
        resolved_config = {
            "scene": tts_config.get("scene") or DEFAULT_TTS_SCENE,
            "style": tts_config.get("style") or DEFAULT_TTS_STYLE,
            "pace": tts_config.get("pace") or DEFAULT_TTS_PACE,
            "accent": tts_config.get("accent") or DEFAULT_TTS_ACCENT,
            "breathiness": tts_config.get("breathiness") or DEFAULT_TTS_BREATHINESS,
            "emotional_arc": tts_config.get("emotional_arc") or DEFAULT_TTS_EMOTIONAL_ARC,
            "vocal_texture": tts_config.get("vocal_texture") or DEFAULT_TTS_VOCAL_TEXTURE,
        }
        
        # Marketplace 试听模式：无 friend/character，跳过 Director's Note 加快响应
        is_preview = (friend is None and character is None)
        return call_google_tts(clean_text, voice, tts_config=resolved_config, preview=is_preview), "wav"
