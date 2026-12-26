import os
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from datetime import timedelta
from django.contrib.auth.models import User
from django.db import transaction
from django.test import RequestFactory
from django.utils.timezone import now
from google.genai import errors as genai_errors
from rest_framework.test import force_authenticate
from web.models.character import Character
from web.models.friend import Friend, Message, MessageStatus
from web.services import photo_service
from web.services.agent_service import AgentService
from web.utils.gemini_key import classify_gemini_error
from web.views.friend import CheckImageView


def _service(friend, **flags):
    return AgentService(friend=friend, user_message_text='hi', api_key='test-key', **flags)


def test_prompt_follows_toggles():
    """
    测试照片 / 联网开关如何影响给 AI 的指令：
    - 默认（纯聊天）：不能发照片、不能联网；用户要求时角色用自己的方式说明，不提界面按钮（不出戏）。
    - 点了 📷：必须调用 generate_selfie。
    - 开着 🌐：可以搜索，只在需要现实信息时用；搜索不可用时和没开联网一样，不编造。
    """
    print("=== Testing Prompt Follows Toggles ===")

    with transaction.atomic():
        user = User.objects.create_user(username='tmp_tools_user', password='x')
        character = Character.objects.create(author=user.userprofile, name='tmp_character')
        friend = Friend.objects.create(me=user.userprofile, character=character)

        prompt = _service(friend).build_prompt()
        assert 'You cannot send a photo' in prompt and 'You cannot look anything up' in prompt
        assert '＋' not in prompt and 'button' not in prompt
        print("✅ 纯聊天: 不能发照片、不能联网，也不会让角色提界面按钮")

        prompt = _service(friend, photo_requested=True).build_prompt()
        assert 'Call generate_selfie exactly once' in prompt
        print("✅ 点了照片: 要求调用 generate_selfie")

        prompt = _service(friend, search_allowed=True).build_prompt()
        assert 'You can use google_search' in prompt
        print("✅ 开着联网: 可以搜索，需要时才用")

        prompt = _service(friend, search_allowed=True).build_prompt(search_failed=True)
        assert 'You cannot look anything up' in prompt and 'google_search' not in prompt
        print("✅ 联网不可用: 不编造实时信息")

        transaction.set_rollback(True)

    print("=== All prompt checks passed ===")


def test_memory_prompt_identifies_user_as_the_subject():
    from types import SimpleNamespace

    friend = SimpleNamespace(
        character=SimpleNamespace(detail=SimpleNamespace(prompt='')),
        memory='- Has a cat named Tofu',
    )
    prompt = _service(friend).build_prompt()
    assert '[Long-term Memory About the User]' in prompt
    assert 'facts about the user you are talking to, not facts about you' in prompt
    assert '- Has a cat named Tofu' in prompt
    friend.memory = '  '
    assert '[Long-term Memory About the User]' not in _service(friend).build_prompt()


def test_check_image_reports_failure():
    """后台生图失败（或生成超时被中断）后，CheckImageView 返回 failed 和原因；别人的消息查不到。"""
    print("=== Testing Image Failure Reporting ===")

    with transaction.atomic():
        owner = User.objects.create_user(username='tmp_image_owner', password='x')
        other = User.objects.create_user(username='tmp_image_other', password='x')
        character = Character.objects.create(author=owner.userprofile, name='tmp_character')
        friend = Friend.objects.create(me=owner.userprofile, character=character)
        parent = Message.objects.create(friend=friend, user_message='📷', output='here you go')
        photo = Message.objects.create(
            friend=friend, reply_to=parent, user_message='', output='',
            message_type='image', status=MessageStatus.FAILED,
            error_code='gemini_paid_required', error_msg='needs billing',
        )

        def check(user):
            request = RequestFactory().get('/api/friend/message/check_image/', {'parent_message_id': parent.id})
            force_authenticate(request, user=user)
            return CheckImageView.as_view()(request).data

        data = check(owner)
        assert 'result' not in data and data['status'] == 'failed' and data['code'] == 'gemini_paid_required', data
        print("✅ 本人查询: failed，原因 gemini_paid_required")

        other_data = check(other)
        assert 'result' not in other_data and other_data['status'] == 'pending', other_data
        print("✅ 其他用户查询同一条消息: 看不到失败记录")

        # 模拟 web 进程重启导致照片一直停在 GENERATING：超过 PHOTO_TIMEOUT 后自动报告为失败
        Message.objects.filter(id=photo.id).update(
            status=MessageStatus.GENERATING, error_code='', error_msg='',
            create_time=now() - photo_service.PHOTO_TIMEOUT - timedelta(seconds=10),
        )
        data = check(owner)
        assert 'result' not in data and data['status'] == 'failed' and data['code'] == 'image_interrupted', data
        print("✅ 超时未完成的照片: 自动返回 failed (image_interrupted)，不会一直转圈")

        transaction.set_rollback(True)

    print("=== All image failure checks passed ===")


def test_classify_free_tier_errors():
    """免费版不提供的功能（limit: 0）和普通的额度用完要区分开。"""
    print("=== Testing Free Tier Error Classification ===")

    def quota_error(message):
        return genai_errors.ClientError(429, {'error': {'code': 429, 'status': 'RESOURCE_EXHAUSTED', 'message': message, 'details': []}})

    not_in_free_tier = quota_error('Quota exceeded for metric: generate_content_free_tier_requests, limit: 0, model: gemini-3.1-flash-lite-image')
    daily_limit = quota_error('Quota exceeded for metric: generate_content_free_tier_requests, limit: 20, model: gemini-3.6-flash')
    assert classify_gemini_error(not_in_free_tier).code == 'gemini_paid_required'
    assert classify_gemini_error(daily_limit).code == 'gemini_quota_exceeded'
    print("✅ 免费版不提供（limit: 0）→ gemini_paid_required；每日额度用完 → gemini_quota_exceeded")

    print("=== All classification checks passed ===")


if __name__ == '__main__':
    test_prompt_follows_toggles()
    test_check_image_reports_failure()
    test_classify_free_tier_errors()
