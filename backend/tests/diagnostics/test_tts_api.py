import os
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

def test_tts_api():
    """
    诊断 Gemini Native 语音合成 (TTS) API 连通性与性能
    
    1. 读取本地配置的 GEMINI_API_KEY。
    2. 调用 tts 工具模块中的 call_google_tts 生成一段文本的语音。
    3. 验证返回的语音数据大小。
    4. 将音频写入 tests/view_tests/ 目录或测试目录下的 wav 文件进行本地存储和校验。
    """
    print("=== Diagnostic: Gemini Native Audio TTS API ===")
    
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("⚠️ Warning: GEMINI_API_KEY is not set in backend/.env.")
        print("Please configure your Gemini API Key to verify functionality.")
        return
        
    print(f"Using Gemini API Key: {api_key[:6]}...{api_key[-4:] if len(api_key) > 10 else ''}")
    
    from web.utils.tts import call_google_tts
    test_text = "你好，我是你的AI朋友。"
    try:
        wav_bytes = call_google_tts(test_text)
        print(f"✅ TTS Success! Received {len(wav_bytes)} bytes of audio data.")
        
        # 保存一个音频样本以作连通性验证
        output_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "gemini_3_1_tts_output.wav")
        with open(output_path, "wb") as f:
            f.write(wav_bytes)
        print(f"   Saved synthesized audio sample to: {output_path}")
    except Exception as e:
        print(f"❌ TTS Failed: {e}")

if __name__ == "__main__":
    test_tts_api()
