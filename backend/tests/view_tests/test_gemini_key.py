import os
import json
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from unittest.mock import patch
from django.core.cache import caches
from django.contrib.auth.models import User
from django.db import transaction
from django.test import RequestFactory
from google.genai import errors as genai_errors
from rest_framework.test import force_authenticate
from web.models.character import Character, CharacterDetail
from web.models.friend import Friend
from web.models.user import UserGeminiKey
from web.utils import gemini_key
from web.services import lore_service
from web.views.friend import FriendChatView
from web.views.account import GeminiKeyView

FAKE_KEY = "AIzaSy" + "TestOnlyKey0000000000000000abcd"


def _call(view, method, user, data=None):
    # 限流计数存在文件里、跨运行保留；回滚后用户 ID 会被复用，所以每次请求前清空，避免测试互相影响
    caches['throttle'].clear()
    factory = RequestFactory()
    if method == 'post':
        request = factory.post('/x/', data=json.dumps(data or {}), content_type='application/json')
    else:
        request = getattr(factory, method)('/x/')
    force_authenticate(request, user=user)
    response = view.as_view()(request)
    response.render()
    return response


def test_gemini_key_endpoint():
    """
    测试 GeminiKeyView：
    - 没有 Key 时返回 has_key=False。
    - 格式不对、验证失败的 Key 都不会被保存。
    - 保存后数据库里只有密文，接口只返回末 4 位，任何响应里都不包含 Key 本身。
    - 删除后恢复为未设置。
    所有测试数据都在事务中创建，结束后回滚，不影响本地数据库。
    """
    print("=== Testing Gemini Key Endpoint ===")

    with transaction.atomic():
        user = User.objects.create_user(username='tmp_key_owner', password='x')

        response = _call(GeminiKeyView, 'get', user)
        assert response.status_code == 200 and response.data['data']['has_key'] is False
        print("✅ 未设置时: has_key=False")

        response = _call(GeminiKeyView, 'post', user, {'api_key': 'too short'})
        assert response.status_code == 400 and response.data['code'] == 'gemini_key_invalid'
        assert not UserGeminiKey.objects.filter(user=user).exists()
        print("✅ 格式不对的 Key: 400，没有保存")

        with patch('web.services.account_service.validate_gemini_key', side_effect=gemini_key.key_invalid()):
            response = _call(GeminiKeyView, 'post', user, {'api_key': FAKE_KEY})
        assert response.status_code == 400 and response.data['code'] == 'gemini_key_invalid'
        assert not UserGeminiKey.objects.filter(user=user).exists()
        print("✅ Google 验证不通过的 Key: 400，没有保存")

        with patch('web.services.account_service.validate_gemini_key'):
            response = _call(GeminiKeyView, 'post', user, {'api_key': FAKE_KEY})
        assert response.status_code == 200, response.data
        assert FAKE_KEY not in response.content.decode()
        record = UserGeminiKey.objects.get(user=user)
        assert record.encrypted_key != FAKE_KEY and FAKE_KEY not in record.encrypted_key
        assert record.key_hint == 'abcd'
        assert gemini_key.get_user_gemini_key(user) == FAKE_KEY
        print("✅ 保存成功: 数据库只有密文，响应里没有 Key，能正确解密")

        response = _call(GeminiKeyView, 'get', user)
        assert response.data['data']['has_key'] is True and response.data['data']['key_hint'] == 'abcd'
        assert FAKE_KEY not in response.content.decode()
        assert 'gemini' not in json.dumps(user.userprofile.to_dict()).lower()
        print("✅ 查询时只返回末 4 位；用户资料 to_dict() 不含 Key")

        response = _call(GeminiKeyView, 'delete', user)
        assert response.status_code == 200 and not UserGeminiKey.objects.filter(user=user).exists()
        print("✅ 删除后数据库里没有记录")

        transaction.set_rollback(True)

    print("=== All endpoint checks passed ===")


def test_keys_are_per_user():
    """每个用户只能取到自己的 Key；没有 Key 的用户会得到 gemini_key_missing。"""
    print("=== Testing Per-User Keys ===")

    with transaction.atomic():
        alice = User.objects.create_user(username='tmp_key_alice', password='x')
        bob = User.objects.create_user(username='tmp_key_bob', password='x')
        carol = User.objects.create_user(username='tmp_key_carol', password='x')
        gemini_key.save_user_gemini_key(alice, FAKE_KEY + 'A')
        gemini_key.save_user_gemini_key(bob, FAKE_KEY + 'B')

        assert gemini_key.get_user_gemini_key(alice) == FAKE_KEY + 'A'
        assert gemini_key.get_user_gemini_key(bob) == FAKE_KEY + 'B'
        try:
            gemini_key.get_user_gemini_key(carol)
            raise AssertionError("carol has no key and should not get one")
        except gemini_key.GeminiKeyError as e:
            assert e.code == 'gemini_key_missing'
        print("✅ alice、bob 各自取到自己的 Key；carol 没有 Key 时得到 gemini_key_missing")

        transaction.set_rollback(True)

    print("=== All per-user checks passed ===")


def test_ai_features_without_key():
    """
    没有 Key 时：
    - 聊天接口直接返回 400 gemini_key_missing，不会开始调用 AI。
    - 作者上传角色背景资料时，索引被标记为失败并说明原因。
    """
    print("=== Testing AI Features Without Key ===")

    with transaction.atomic():
        user = User.objects.create_user(username='tmp_no_key_user', password='x')
        character = Character.objects.create(author=user.userprofile, name='tmp_character', is_public=True)
        friend = Friend.objects.create(me=user.userprofile, character=character)

        response = _call(FriendChatView, 'post', user, {'friend_id': friend.id, 'message': 'hi'})
        assert response.status_code == 400 and response.data['code'] == 'gemini_key_missing', response.data
        print("✅ 聊天: 400 gemini_key_missing")

        # 没有 Key：索引任务把状态标记为 failed 并说明原因（向量库用假的，不碰磁盘）
        CharacterDetail.objects.filter(character=character).update(lore_text='some lore')
        with patch('web.services.lore_service.vector_db.delete_character_lore_index'):
            lore_service.run_indexing(character.id)
        character.refresh_from_db()
        assert character.lore_status == 'failed' and 'Gemini API key' in character.lore_error, character.lore_error
        print("✅ 背景资料索引: 标记为 failed，并提示需要设置 Key")

        # 清空背景资料只是删除旧索引，不需要调用 AI，所以没有 Key 也能完成
        CharacterDetail.objects.filter(character=character).update(lore_text='')
        with patch('web.services.lore_service.vector_db.delete_character_lore_index') as delete_index:
            lore_service.run_indexing(character.id)
        delete_index.assert_called_once_with(character.id)
        character.refresh_from_db()
        assert character.lore_status == 'success', character.lore_error
        print("✅ 清空背景资料: 不需要 Key，直接删除旧索引")

        transaction.set_rollback(True)

    print("=== All no-key checks passed ===")


def test_classify_gemini_error():
    """Gemini 返回的错误能被识别为对应的提示；与 Key 无关的错误返回 None。"""
    print("=== Testing Error Classification ===")

    def api_error(code, status, message, reason=None):
        details = [{'reason': reason}] if reason else []
        return genai_errors.ClientError(code, {'error': {'code': code, 'status': status, 'message': message, 'details': details}})

    cases = [
        ('Key 无效', api_error(400, 'INVALID_ARGUMENT', 'API key not valid.', 'API_KEY_INVALID'), 'gemini_key_invalid'),
        ('额度用完', api_error(429, 'RESOURCE_EXHAUSTED', 'Quota exceeded.'), 'gemini_quota_exceeded'),
        ('没有权限', api_error(403, 'PERMISSION_DENIED', 'Permission denied.'), 'gemini_key_forbidden'),
        ('其他请求错误', api_error(400, 'INVALID_ARGUMENT', 'Bad prompt.'), None),
        ('普通异常', ValueError('boom'), None),
    ]
    for label, exc, expected in cases:
        result = gemini_key.classify_gemini_error(exc)
        actual = result.code if result else None
        assert actual == expected, f"{label}: expected {expected}, got {actual}"
        print(f"✅ {label}: {actual}")

    print("=== All classification checks passed ===")


if __name__ == '__main__':
    test_gemini_key_endpoint()
    test_keys_are_per_user()
    test_ai_features_without_key()
    test_classify_gemini_error()
