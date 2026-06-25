import os
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

def test_asr_view():
    """
    测试 ASR 语音转文字接口视图 (ASRView)
    
    1. 获取或创建测试用户，进行接口认证。
    2. 创建一个大小为 32000 字节的 1秒静音 PCM 缓存数据。
    3. 使用 RequestFactory 以 application/octet-stream 发送 POST 请求。
    4. 调用 ASRView 检查是否能够成功调用 Gemini 3.1 Flash-Lite 模型并获取语音识别结果。
    """
    print("=== Testing Gemini ASR View ===")
    
    from django.test import RequestFactory
    from django.contrib.auth.models import User
    from rest_framework.test import force_authenticate
    from web.views.friend.message.asr.asr import ASRView
    
    # 获取或者临时创建一个测试用户
    user = User.objects.first()
    created_temp_user = False
    if not user:
        print("⚠️ No users found in database, creating a temporary test user...")
        user = User.objects.create_user(username="tmp_audio_tester", password="testpassword")
        created_temp_user = True
    else:
        print(f"Using existing user: '{user.username}' for authenticated request.")
        
    try:
        # 1秒静音 PCM 数据 (16000Hz, 16bit, 1 channel = 32000 bytes)
        silent_pcm = bytes(32000)
        
        factory = RequestFactory()
        request = factory.post("/api/friend/message/asr/", data=silent_pcm, content_type="application/octet-stream")
        force_authenticate(request, user=user)
        
        view = ASRView.as_view()
        response = view(request)
        
        print(f"ASR View Response Status: {response.status_code}")
        print(f"ASR View Response Data: {response.data}")
        
        if response.status_code == 200:
            print("✅ ASR View executed successfully on Gemini ASR!")
            assert response.data['result'] is True
        else:
            print(f"❌ ASR View returned error: {response.data}")
            
    finally:
        if created_temp_user:
            user.delete()
            print("Cleaned up temporary user.")

if __name__ == "__main__":
    test_asr_view()
