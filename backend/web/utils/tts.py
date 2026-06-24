import os
import io
import wave
from typing import Optional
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

def call_google_tts(text: str, voice_name: Optional[str] = None) -> bytes:
    """
    Call Gemini 3.1 Flash TTS API using GenAI SDK.
    Returns standard WAV bytes.
    """
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not configured in .env file.")
        
    # Map custom or GCP voice names to Gemini prebuilt voices: Puck, Charon, Kore, Fenrir, Aoede
    # Default is Aoede (pleasant female voice)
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
        # Heuristics for legacy neural2/journey voice names mapping to similar genders
        elif "neural2-b" in voice_lower or "neural2-d" in voice_lower or "journey-f" in voice_lower:
            gemini_voice = "Charon" # Male
        elif "neural2-c" in voice_lower or "neural2-f" in voice_lower or "journey-o" in voice_lower:
            gemini_voice = "Aoede"  # Female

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
        
    # Convert raw PCM16 (24000Hz) to a valid WAV file
    return pcm_to_wav(audio_bytes, sample_rate=24000)
