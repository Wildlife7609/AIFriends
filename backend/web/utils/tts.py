import os
import io
import wave
import re
import asyncio
from typing import Optional, Tuple
from google import genai
from google.genai import types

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
    
    # 仅在非 gemini 提供商时清除中括号标签
    if provider != "gemini":
        text = re.sub(r'\[[^\]]*\]', '', text)
        
    text = re.sub(r'\s+', ' ', text).strip()
    return text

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



def call_google_tts(text: str, voice_name: Optional[str] = None, tts_config: Optional[dict] = None) -> bytes:
    """
    Call Gemini 3.1 Flash TTS API using GenAI SDK.
    Returns standard WAV bytes.
    """
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not configured in .env file.")
        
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
            
    client = genai.Client(api_key=api_key)
    
    prompt_content = text
    if tts_config:
        director_note = (
            f"[Director's note: speak using these vocal traits - "
            f"Scene/Environment: {tts_config.get('scene')}, "
            f"Emotional/Speaking Style: {tts_config.get('style')}, "
            f"Pace/Speed: {tts_config.get('pace')}, "
            f"Accent: {tts_config.get('accent')}, "
            f"Breathiness: {tts_config.get('breathiness')}, "
            f"Emotional Arc: {tts_config.get('emotional_arc')}, "
            f"Vocal Texture: {tts_config.get('vocal_texture')}] "
        )
        prompt_content = director_note + text
    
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
                    if part.inline_data:
                        audio_bytes = part.inline_data.data
                        break
                        
    if not audio_bytes:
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
    if not clean_text:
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
        
        return call_google_tts(clean_text, voice, tts_config=resolved_config), "wav"
        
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
        
        return call_google_tts(clean_text, voice, tts_config=resolved_config), "wav"
