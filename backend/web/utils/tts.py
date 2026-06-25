import os
import io
import wave
import re
import asyncio
from typing import Optional, Tuple
from google import genai
from google.genai import types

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
    e.g. "（整了整衣襟）你好啊" -> "你好啊"
    e.g. "(sighs) hello there" -> "hello there"
    e.g. "*smiles* I am happy" -> "I am happy"
    """
    if not text:
        return ""
    # Remove Chinese parentheses and content
    text = re.sub(r'（[^）]*）', '', text)
    # Remove English parentheses and content
    text = re.sub(r'\([^)]*\)', '', text)
    # Remove asterisks and content
    text = re.sub(r'\*[^*]*\*', '', text)
    # Clean up excess spaces or line breaks
    text = re.sub(r'\s+', ' ', text).strip()
    return text

async def _edge_tts_async(text: str, voice: str) -> bytes:
    import edge_tts
    communicate = edge_tts.Communicate(text, voice)
    audio_data = bytearray()
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio_data.extend(chunk["data"])
    return bytes(audio_data)

def call_edge_tts(text: str, voice_name: Optional[str] = None) -> bytes:
    """
    Call Microsoft Edge TTS API to synthesize text to speech.
    Returns standard MP3 bytes.
    """
    voice = voice_name or "zh-CN-XiaoxiaoNeural"
    try:
        # Run async function in a synchronous context
        return asyncio.run(_edge_tts_async(text, voice))
    except Exception as e:
        print(f"Edge TTS error: {e}")
        # Return fallback empty bytes or raise
        raise e

def call_google_tts(text: str, voice_name: Optional[str] = None) -> bytes:
    """
    Call Gemini 3.1 Flash TTS API using GenAI SDK.
    Returns standard WAV bytes.
    """
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not configured in .env file.")
        
    gemini_voice = "Aoede"
    if voice_name:
        voice_lower = voice_name.lower()
        if "puck" in voice_lower:
            gemini_voice = "Puck"
        elif "charon" in voice_lower:
            gemini_voice = "Charon"
        elif "kore" in voice_lower:
            gemini_voice = "Kore"
        elif "fenrir" in voice_lower:
            gemini_voice = "Fenrir"
        elif "aoede" in voice_lower:
            gemini_voice = "Aoede"
            
    client = genai.Client(api_key=api_key)
    
    response = client.models.generate_content(
        model='gemini-3.1-flash-tts-preview',
        contents=text,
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

def synthesize_audio(text: str, voice_id: Optional[str] = None, gender: Optional[str] = 'female') -> Tuple[bytes, str]:
    """
    Main TTS router (Factory Pattern).
    Returns a tuple: (audio_bytes, format_extension)
    format_extension is either "mp3" or "wav".
    """
    # 1. Clean brackets and action descriptions
    clean_text = clean_text_for_tts(text)
    if not clean_text:
        return b"", "mp3"
        
    # 2. Parse provider and actual voice name
    provider = None
    actual_voice = None
    
    if voice_id and ":" in voice_id:
        parts = voice_id.split(":", 1)
        provider = parts[0].lower()
        actual_voice = parts[1]
    
    # If no provider specified in voice_id, default to the global setting in .env
    if not provider:
        provider = os.environ.get("TTS_PROVIDER", "edge").lower()
        actual_voice = voice_id
        
    # 3. Route to the appropriate engine
    if provider == "gemini":
        # Resolve default voice if empty
        voice = actual_voice or ("Charon" if gender == "male" else "Aoede")
        return call_google_tts(clean_text, voice), "wav"
        
    elif provider == "siliconflow":
        return call_siliconflow_tts(clean_text, actual_voice), "mp3"
        
    else:
        # Default to Edge TTS
        voice = actual_voice or ("zh-CN-YunxiNeural" if gender == "male" else "zh-CN-XiaoxiaoNeural")
        return call_edge_tts(clean_text, voice), "mp3"
