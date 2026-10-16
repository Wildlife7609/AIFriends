import os
import sys
import time
import django

sys.path.append("/Users/guoyilin/AIFriends/backend")

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

def test_tts_api():
    """
    诊断 Gemini Native 语音合成 (TTS) 流式 API 连通性与实时性能
    """
    print("=== Diagnostic: Gemini Native Audio TTS Streaming API ===")
    
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("⚠️ Warning: GEMINI_API_KEY is not set. Run with: GEMINI_API_KEY=your-key python -m tests.diagnostics.test_tts_api")
        print("Please configure your Gemini API Key to verify functionality.")
        return
        
    print(f"Using Gemini API Key: {api_key[:6]}...{api_key[-4:] if len(api_key) > 10 else ''}")
    
    from web.utils.tts import call_google_tts_stream, pcm_to_wav
    test_text = "你好！很高兴遇见你，这是一段完整的原生流式语音合成测试音频。"
    
    try:
        print(f"\n[测试文本]: {test_text}")
        print("正在建立流式连接并请求 TTS API...")
        
        t0 = time.monotonic()
        t_first = None
        chunk_count = 0
        pcm_accumulated = bytearray()
        
        for pcm_chunk in call_google_tts_stream(test_text, voice_name="Aoede", api_key=api_key):
            if pcm_chunk:
                chunk_count += 1
                if t_first is None:
                    t_first = time.monotonic()
                    print(f"⚡ [首个音频 Chunk 到达] 首包耗时: {t_first - t0:.2f} 秒")
                print(f"  ↳ 收到 Chunk #{chunk_count}: {len(pcm_chunk)} 字节 PCM 数据 (t={time.monotonic() - t0:.2f}s)")
                pcm_accumulated.extend(pcm_chunk)
                
        total_time = time.monotonic() - t0
        print(f"\n✅ [TTS 流式传输完成] 共收到 {chunk_count} 个分片, 总计 {len(pcm_accumulated)} 字节 PCM 数据, 总耗时 {total_time:.2f} 秒")
        
        # 将 PCM 数据封装为标准 WAV 文件保存在本地供试听
        wav_bytes = pcm_to_wav(bytes(pcm_accumulated), sample_rate=24000)
        output_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "gemini_stream_tts_output.wav")
        with open(output_path, "wb") as f:
            f.write(wav_bytes)
        print(f"📁 已将合成的音频保存至本地: {output_path}")
        print(f"💡 你可以直接在终端执行: afplay {output_path} 来试听播放！")
        
    except Exception as e:
        print(f"❌ TTS Failed: {e}", exc_info=True)

if __name__ == "__main__":
    test_tts_api()

