import os
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from unittest.mock import patch
from django.contrib.auth.models import User
from django.db import transaction
from web.models.character import Character
from web.models.friend import Friend
from web.utils.gemini_key import save_user_gemini_key
from web.views.friend.message.asr.asr import ASRView
from tests.helpers import FAKE_KEY, FakeGenaiClient, call_view, quota_error

FAKE_AUDIO = b'\x00' * 32000  # 1 秒静音
GEMINI = 'web.views.friend.message.asr.asr.gemini_client'


def _post(user, body, friend=None):
    query = {'friend_id': friend.id} if friend else None
    return call_view(ASRView, 'post', user, raw_body=body, query=query, content_type='audio/webm')


def test_asr():
    """
    测试语音识别 ASRView：
    - 正常识别，返回文字。
    - 空音频返回 400。
    - 没有 Key 返回 gemini_key_missing；Key 额度用完返回 429 gemini_quota_exceeded。
    """
    print("=== Testing ASR View ===")
    with transaction.atomic():
        user = User.objects.create_user(username='tmp_asr_user', password='x')
        character = Character.objects.create(author=user.userprofile, name='tmp_character')
        friend = Friend.objects.create(me=user.userprofile, character=character)

        response = _post(user, FAKE_AUDIO, friend)
        assert response.status_code == 400 and response.data['code'] == 'gemini_key_missing', response.data
        print("✅ 没有 Key: 400 gemini_key_missing")

        save_user_gemini_key(user, FAKE_KEY)
        fake = FakeGenaiClient(text='  你好呀  ')
        with patch(GEMINI, lambda key: fake):
            response = _post(user, FAKE_AUDIO, friend)
        assert response.status_code == 200 and response.data['text'] == '你好呀', response.data
        # 识别指令放在 system_instruction 里（放在内容里时模型不够遵守，实测偶尔会输出繁体）
        call = fake.calls[0]
        assert 'LANGUAGE MATCHING' in call['config'].system_instruction
        assert all(not isinstance(c, str) for c in call['contents']), '内容里只放录音'
        print("✅ 识别指令在 system_instruction 中，内容里只有录音")
        print("✅ 正常识别: 返回去掉首尾空白的文字")

        assert _post(user, b'', friend).status_code == 400
        print("✅ 空音频: 400")

        with patch(GEMINI, lambda key: FakeGenaiClient(error=quota_error())):
            response = _post(user, FAKE_AUDIO, friend)
        assert response.status_code == 429 and response.data['code'] == 'gemini_quota_exceeded', response.data
        print("✅ 额度用完: 429 gemini_quota_exceeded")

        transaction.set_rollback(True)


if __name__ == '__main__':
    test_asr()
