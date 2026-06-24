import os
import django

# Initialize Django first
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

def test_google_audio():
    print("=== Testing Gemini Native Audio APIs ===")
    
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("⚠️ Warning: GEMINI_API_KEY is not set in backend/.env.")
        print("Please configure your Gemini API Key to verify functionality.")
        return
        
    print(f"Using Gemini API Key: {api_key[:6]}...{api_key[-4:] if len(api_key) > 10 else ''}")
    
    # 1. Test TTS (Text-to-Speech)
    print("\n[Test 1] Testing Gemini 3.1 Flash Text-to-Speech...")
    from web.utils.tts import call_google_tts
    test_text = "你好，我是你的AI朋友。"
    try:
        wav_bytes = call_google_tts(test_text)
        print(f"✅ TTS Success! Received {len(wav_bytes)} bytes of audio data.")
        # Save a sample output to verify
        output_path = os.path.join(os.path.dirname(__file__), "test_output.wav")
        with open(output_path, "wb") as f:
            f.write(wav_bytes)
        print(f"   Saved synthesized audio sample to: {output_path}")
    except Exception as e:
        print(f"❌ TTS Failed: {e}")
        return

    # 2. Test ASR (Speech-to-Text)
    print("\n[Test 2] Testing Gemini 3.5 Flash Speech-to-Text via ASRView...")
    from django.test import RequestFactory
    from django.contrib.auth.models import User
    from rest_framework.test import force_authenticate
    from web.views.friend.message.asr.asr import ASRView
    
    # Get or create a test user
    user = User.objects.first()
    created_temp_user = False
    if not user:
        print("⚠️ No users found in database, creating a temporary test user...")
        user = User.objects.create_user(username="tmp_audio_tester", password="testpassword")
        created_temp_user = True
    else:
        print(f"Using existing user: '{user.username}' for authenticated request.")
        
    try:
        # Create a tiny 1-second silent PCM buffer (16000 samples, 16bit = 32000 bytes)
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
        else:
            print(f"❌ ASR View returned error: {response.data}")
            
    finally:
        if created_temp_user:
            user.delete()
            print("Cleaned up temporary user.")

if __name__ == "__main__":
    test_google_audio()
