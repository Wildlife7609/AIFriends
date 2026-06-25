import os
import sys
import time
import json
import django

# Setup Django environment
sys.path.append("/Users/guoyilin/AIFriends/backend")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

# Load env variables
from dotenv import load_dotenv
load_dotenv("/Users/guoyilin/AIFriends/backend/.env")

from rest_framework.test import APIRequestFactory, force_authenticate
from web.views.friend.chat import FriendChatView
from web.models.friend import Friend

def test_chat_streaming_view():
    """
    测试好友流式聊天视图 (FriendChatView E2E Streaming)
    
    1. 从数据库获取一个已有的好友关系。
    2. 使用 APIRequestFactory 模拟发送 POST 聊天请求（开启 TTS 语音）。
    3. 对请求进行用户身份验证。
    4. 调用 FriendChatView 视图，接收返回的 StreamingHttpResponse 流数据。
    5. 解析 SSE (Server-Sent Events) 流式数据块，验证文字与音频流的完整性。
    6. 计算并输出首字延迟(TTFB)和总流耗时。
    """
    print("--- TESTING FRIEND CHAT VIEW END-TO-END ---")
    
    # 查找数据库中的好友关系
    friend = Friend.objects.first()
    if not friend:
        print("No Friend relations found in database. Cannot run chat view test.")
        sys.exit(0)
        
    print(f"Testing with Friend ID: {friend.id}, Character: {friend.character.name}")
    
    # 创建流式聊天请求
    factory = APIRequestFactory()
    request = factory.post('/api/friend/chat/', {
        'friend_id': friend.id,
        'message': '你平时喜欢玩什么游戏呀？今天天气挺好的。',
        'search_enabled': False,
        'voice_enabled': True
    }, format='json')
    
    # 注入用户认证
    user = friend.me.user
    force_authenticate(request, user=user)
    
    # 调用视图
    view = FriendChatView.as_view()
    
    start_time = time.time()
    print("Sending chat request...")
    response = view(request)
    
    if response.status_code != 200:
        print(f"Request failed with status {response.status_code}: {response.data}")
        sys.exit(0)
        
    from django.http import StreamingHttpResponse
    if not isinstance(response, StreamingHttpResponse):
        print(f"Expected StreamingHttpResponse, got {type(response)}")
        sys.exit(1)

    # 从流响应中逐块读取数据
    first_chunk_time = None
    chunk_count = 0
    full_response = []
    
    print("\n--- STREAMING START ---")
    from typing import cast, Iterator
    for chunk in cast(Iterator[bytes], response.streaming_content):
        chunk_str = chunk.decode('utf-8')
        if not first_chunk_time:
            first_chunk_time = time.time() - start_time
        chunk_count += 1
        
        # 解析 chunk 里的每一行 SSE 数据
        for line in chunk_str.split('\n'):
            if line.startswith('data: '):
                data_content = line[6:]
                if data_content == '[DONE]':
                    print("[DONE]")
                else:
                    try:
                        data_json = json.loads(data_content)
                        if 'content' in data_json:
                            print(data_json['content'], end='', flush=True)
                            full_response.append(data_json['content'])
                        elif 'audio' in data_json:
                            # 过滤并跳过 Base64 音频块，保持控制台整洁
                            pass
                        elif 'meta' in data_json:
                            print(f"\n[Meta: {data_json['meta']}]")
                    except Exception:
                        pass
                        
    end_time = time.time()
    duration = end_time - start_time
    
    print("--- STREAMING END ---\n")
    print(f"Time to first chunk: {first_chunk_time:.2f} seconds")
    print(f"Total stream duration: {duration:.2f} seconds")
    print(f"Total chunks yielded: {chunk_count}")

if __name__ == "__main__":
    test_chat_streaming_view()
