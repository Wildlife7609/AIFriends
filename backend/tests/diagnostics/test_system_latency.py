import os
import sys
import time
import django

# Setup Django environment so we can import django models and settings
sys.path.append("/Users/guoyilin/AIFriends/backend")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

# Load env variables manually
from dotenv import load_dotenv
load_dotenv("/Users/guoyilin/AIFriends/backend/.env")

def run_latency_diagnostic():
    """
    系统性能与响应延迟诊断脚本 (System Latency Diagnostic)
    
    1. 测试 LangChain 调用 Gemini 大模型的响应速度与延迟 (测试 3.5-flash / 2.5-flash 等模型)。
    2. 测试 Google GenAI 向量 Embedding API (gemini-embedding-2) 连通与延迟。
    3. 测试本地向量检索库 LanceDB 查询角色 Lore 的响应时间。
    4. 测试 Edge TTS 语音合成接口的耗时与返回数据大小。
    5. 测试 Google TTS (gemini-3.1-flash-tts-preview) 语音合成接口的耗时与返回数据大小。
    """
    print("--- DIAGNOSING SYSTEM LATENCY ---")
    
    # Test 1: LangChain LLM 性能诊断
    print("\n[Test 1] Testing LangChain LLM (gemini-3.5-flash) query...")
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
        from langchain_core.messages import HumanMessage
        
        start_time = time.time()
        llm = ChatGoogleGenerativeAI(
            model="gemini-3.5-flash",
            google_api_key=os.environ.get("GEMINI_API_KEY"),
        )
        msg = HumanMessage(content="Hello, answer in 3 words.")
        res = llm.invoke([msg])
        duration = time.time() - start_time
        print(f"Result: {res.content}")
        print(f"LLM (gemini-3.5-flash) latency: {duration:.2f} seconds")
    except Exception as e:
        print(f"LLM (gemini-3.5-flash) failed: {e}")
    
    # Test 1b: 对比其它 Flash 系列模型响应速度
    for model_name in ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-3.1-flash-lite"]:
        print(f"\n[Test 1b] Testing LangChain LLM ({model_name}) query...")
        try:
            start_time = time.time()
            llm = ChatGoogleGenerativeAI(
                model=model_name,
                google_api_key=os.environ.get("GEMINI_API_KEY"),
            )
            msg = HumanMessage(content="Hello, answer in 3 words.")
            res = llm.invoke([msg])
            duration = time.time() - start_time
            print(f"Result: {res.content}")
            print(f"LLM ({model_name}) latency: {duration:.2f} seconds")
        except Exception as e:
            print(f"LLM ({model_name}) failed: {e}")
            
    # Test 2: 向量嵌入 (Embeddings) API 延迟诊断
    print("\n[Test 2] Testing Google GenAI Embeddings API (gemini-embedding-2)...")
    try:
        from google import genai
        start_time = time.time()
        client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
        response = client.models.embed_content(
            model="gemini-embedding-2",
            contents="Hello vector test",
            config={"output_dimensionality": 768}
        )
        duration = time.time() - start_time
        embeddings = response.embeddings
        if embeddings and len(embeddings) > 0:
            print(f"Embedding vector size: {len(embeddings[0].values)}")
        else:
            print("No embeddings returned.")
        print(f"Embedding API latency: {duration:.2f} seconds")
    except Exception as e:
        print(f"Embedding API failed: {e}")
        
    # Test 3: 向量检索 LanceDB 延迟诊断
    print("\n[Test 3] Testing LanceDB query_character_lore...")
    try:
        from web.utils.vector_db import query_character_lore
        start_time = time.time()
        # 尝试检索 character_id = 1 (若存在) 或其他
        res = query_character_lore(1, "你好", top_k=3)
        duration = time.time() - start_time
        print(f"LanceDB Query result: {res}")
        print(f"LanceDB Query latency: {duration:.2f} seconds")
    except Exception as e:
        print(f"LanceDB Query failed: {e}")
        
    # Test 4: Edge TTS 语音合成延迟诊断
    print("\n[Test 4] Testing Edge TTS Synthesis...")
    try:
        from web.utils.tts import synthesize_audio
        start_time = time.time()
        # 合成一小段语音
        audio_bytes, fmt = synthesize_audio("你好，我是测试语音。", "edge:zh-CN-XiaoxiaoNeural", "female")
        duration = time.time() - start_time
        print(f"Edge TTS Synthesis size: {len(audio_bytes)} bytes, format: {fmt}")
        print(f"Edge TTS Synthesis latency: {duration:.2f} seconds")
    except Exception as e:
        print(f"Edge TTS Synthesis failed: {e}")
        
    # Test 5: Google TTS (Gemini) 语音合成延迟诊断
    print("\n[Test 5] Testing Google TTS Synthesis (gemini-3.1-flash-tts-preview)...")
    try:
        from web.utils.tts import synthesize_audio
        start_time = time.time()
        audio_bytes, fmt = synthesize_audio("你好，我是测试语音。", "gemini:Aoede", "female")
        duration = time.time() - start_time
        print(f"Google TTS Synthesis size: {len(audio_bytes)} bytes, format: {fmt}")
        print(f"Google TTS Synthesis latency: {duration:.2f} seconds")
    except Exception as e:
        print(f"Google TTS Synthesis failed: {e}")
        
    print("\n--- DIAGNOSTIC COMPLETE ---")

if __name__ == "__main__":
    run_latency_diagnostic()
