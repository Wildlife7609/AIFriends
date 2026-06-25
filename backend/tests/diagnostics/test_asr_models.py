import os
import sys
import django

# Setup Django
sys.path.append("/Users/guoyilin/AIFriends/backend")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

# Load env variables
from dotenv import load_dotenv
load_dotenv("/Users/guoyilin/AIFriends/backend/.env")

from google import genai
from google.genai import types

def run_asr_models_diagnostic():
    """
    语音转文字 (ASR) 诊断脚本 (Evaluate ASR Across Models)
    
    1. 从测试音频文件中载入一段已录制好的 WAV 语音。
    2. 利用官方的 google-genai SDK 调用不同的大语言模型 (如 gemini-3.1-flash-lite, gemini-3.5-flash 等)。
    3. 送入音频文件并使用特定 Prompt 指令，诊断并对比各个模型的 ASR 文本转录质量及可用性。
    """
    # 载入现有的 wav 资源文件
    wav_path = "/Users/guoyilin/AIFriends/backend/tests/test_output.wav"
    if not os.path.exists(wav_path):
        print(f"❌ Test audio file not found at: {wav_path}")
        return
        
    with open(wav_path, "rb") as f:
        wav_bytes = f.read()
        
    api_key = os.environ.get("GEMINI_API_KEY")
    client = genai.Client(api_key=api_key)
    
    models_to_test = ["gemini-3.1-flash-lite", "gemini-2.0-flash", "gemini-2.0-flash-lite", "gemini-flash-latest", "gemini-3.5-flash"]
    
    print("--- TESTING ASR ON DIFFERENT MODELS USING OFFICIAL SDK ---")
    
    for model in models_to_test:
        print(f"\n[Model: {model}]")
        try:
            response = client.models.generate_content(
                model=model,
                # pyrefly: ignore [bad-argument-type]
                contents=[
                    types.Part.from_bytes(
                        data=wav_bytes,
                        mime_type='audio/wav'
                    ),
                    "Transcribe the following audio. If it is silent or contains no speech, output nothing. Otherwise, output the transcribed text exactly. Do not add any explanation, commentary, or formatting."
                ]
            )
            print(f"ASR Output: '{response.text or ''}'")
        except Exception as e:
            print(f"ASR Failed: {e}")

if __name__ == "__main__":
    run_asr_models_diagnostic()
