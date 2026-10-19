import os
import time
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from unittest.mock import patch
from django.contrib.auth.models import User
from django.core.cache import caches
from django.core.files.storage import InMemoryStorage
from django.db import transaction
from web.models.character import Character, CharacterDetail
from web.models.friend import Friend, Message
from web.services.agent_service import AgentService, image_failure_cache_key
from web.utils.gemini_key import save_user_gemini_key
from web.views.friend.chat import FriendChatView
from web.views.friend.message.check_image import CheckImageView
from tests.helpers import (
    FAKE_KEY, FAKE_IMAGE_BYTES, FAKE_SEARCH_SUGGESTIONS, FakeGemini, FakeGenaiClient, free_tier_image_error, server_busy_error,
    call_view, sse_events,
)


def _setup(username):
    user = User.objects.create_user(username=username, password='x')
    save_user_gemini_key(user, FAKE_KEY)
    character = Character.objects.create(author=user.userprofile, name='tmp_chat_character')
    CharacterDetail.objects.create(character=character, prompt='You are a test character.', image_prompt='test look')
    return user, Friend.objects.create(me=user.userprofile, character=character)


def _chat(user, friend, fake, **flags):
    with patch('web.services.agent_service._create_base_llm', lambda key: fake):
        response = call_view(FriendChatView, 'post', user, {'friend_id': friend.id, 'message': 'hi', **flags})
        return response, sse_events(response)


def test_plain_chat():
    """普通聊天：流式返回文字和 meta，保存一条消息，不调用任何工具、不联网。"""
    print("=== Testing Plain Chat ===")
    with transaction.atomic():
        user, friend = _setup('tmp_chat_plain')
        fake = FakeGemini(reply='nice to meet you')
        response, events = _chat(user, friend, fake)

        text = ''.join(e.get('content', '') for e in events).strip()
        assert response.status_code == 200 and text == 'nice to meet you', (response.status_code, text)
        assert any('meta' in e for e in events) and not any('error' in e or 'warning' in e for e in events)
        assert Message.objects.filter(friend=friend).count() == 1
        assert fake.calls[0]['tool_choice'] is None and not fake.calls[0]['with_search']
        assert 'You cannot send a photo' in fake.calls[0]['system']
        print("✅ 流式文字 + meta 正常，保存 1 条消息，没有工具和联网")
        transaction.set_rollback(True)


def test_photo_free_key_fails_with_reason():
    """点了 📷 但 Key 是免费版：强制调用 generate_selfie，前端收到 image_pending，随后 check_image 返回需要付费。"""
    print("=== Testing Photo With Free Key ===")
    with transaction.atomic():
        user, friend = _setup('tmp_chat_photo_free')
        fake = FakeGemini(reply='here is my photo')
        with patch('web.services.agent_service.gemini_client', lambda key: FakeGenaiClient(error=free_tier_image_error())):
            response, events = _chat(user, friend, fake, photo=True)
            pending = next(e for e in events if e.get('type') == 'image_pending')
            print(f"✅ 第一次调用被强制要求拍照（tool_choice={fake.calls[0]['tool_choice']}），前端收到 image_pending")
            assert fake.calls[0]['tool_choice'] == 'generate_selfie'

            for _ in range(50):
                data = call_view(CheckImageView, 'get', user, query={'parent_message_id': pending['parent_message_id']}).data
                if data['status'] != 'pending':
                    break
                time.sleep(0.1)
        assert data['status'] == 'failed' and data['code'] == 'gemini_paid_required', data
        print("✅ check_image 返回 failed: gemini_paid_required")
        caches['shared'].delete(image_failure_cache_key(pending['parent_message_id']))
        transaction.set_rollback(True)


def test_photo_success_saves_image():
    """生图成功：图片存入存储，并作为主消息的回复保存，check_image 能取到。"""
    print("=== Testing Photo Success ===")
    with transaction.atomic():
        user, friend = _setup('tmp_chat_photo_ok')
        parent = Message.objects.create(friend=friend, user_message='📷', output='here you go')
        service = AgentService(friend=friend, user_message_text='📷', api_key=FAKE_KEY, photo_requested=True)
        service.notify_parent_saved(parent)
        storage = InMemoryStorage()
        with patch('web.services.agent_service.gemini_client', lambda key: FakeGenaiClient(image=FAKE_IMAGE_BYTES)), \
                patch('web.services.agent_service.default_storage', storage), \
                patch('web.services.agent_service.close_old_connections', lambda: None):
            # 直接在当前线程运行（后台线程用不了这个未提交的测试事务）
            service._async_generate_and_save_image('on a beach')

        image_msg = Message.objects.get(reply_to=parent, message_type='image')
        assert storage.exists(image_msg.output), image_msg.output
        print(f"✅ 图片已保存（{image_msg.output}），并关联到主消息")
        transaction.set_rollback(True)


def test_search_falls_back_without_search():
    """开着 🌐 但搜索不可用（免费 Key 返回 429）：改为不联网回答，并提示原因，对话照常保存。"""
    print("=== Testing Web Search Fallback ===")
    with transaction.atomic():
        user, friend = _setup('tmp_chat_search')
        fake = FakeGemini(reply='I could not look it up', search_fails=True)
        response, events = _chat(user, friend, fake, search=True)

        text = ''.join(e.get('content', '') for e in events).strip()
        warning = next((e for e in events if 'warning' in e), None)
        assert text == 'I could not look it up' and warning and warning['code'] == 'gemini_search_unavailable', events
        assert fake.calls[0]['with_search'] and not fake.calls[1]['with_search']
        assert "can't check that right now" in fake.calls[1]['system']
        assert Message.objects.filter(friend=friend).count() == 1
        print("✅ 联网失败后改为不联网回答，指令已改写，收到 gemini_search_unavailable 提示")
        transaction.set_rollback(True)


def test_search_suggestions_only_when_searched():
    """
    开着 🌐：模型真的搜索了，才把 Google 的搜索建议发给前端（条款要求原样显示）；
    模型判断不需要搜索、或没开联网，都不发送。搜索建议按条款不保存进数据库。
    """
    print("=== Testing Search Suggestions ===")
    for flags, fake, expected, label in [
        ({'search': True}, FakeGemini(reply='the answer'), FAKE_SEARCH_SUGGESTIONS, '开着联网且搜索了'),
        ({'search': True}, FakeGemini(reply='hi', searches=False), None, '开着联网但不需要搜索'),
        ({}, FakeGemini(reply='hi'), None, '没开联网'),
    ]:
        with transaction.atomic():
            user, friend = _setup('tmp_chat_search_suggestions')
            response, events = _chat(user, friend, fake, **flags)
            suggestions = next((e['search_suggestions'] for e in events if 'search_suggestions' in e), None)
            assert suggestions == expected and not any('warning' in e for e in events), events
            assert fake.calls[0]['with_search'] == bool(flags), fake.calls
            message = Message.objects.get(friend=friend)
            stored = message.output + getattr(getattr(message, 'llm_detail', None), 'input', '')
            assert 'google.com/search' not in stored, '搜索建议不应保存'
            print(f"✅ {label}: {'收到搜索建议' if suggestions else '没有搜索建议'}")
            transaction.set_rollback(True)


def test_voice_failure_is_reported():
    """文字已回复但语音生成失败（如 Google 繁忙）：保存文字，并告诉前端这条没有语音及原因。"""
    print("=== Testing Voice Failure ===")
    with transaction.atomic():
        user, friend = _setup('tmp_chat_voice_fail')

        def busy_tts(*args, **kwargs):
            raise server_busy_error()
            yield

        with patch('web.views.friend.chat.synthesize_audio_stream', busy_tts):
            response, events = _chat(user, friend, FakeGemini(reply='hello'), voice_enabled=True)
        warning = next((e for e in events if 'warning' in e), None)
        assert warning and warning['code'] == 'service_unavailable' and warning['warning'].startswith('No voice'), events
        assert Message.objects.filter(friend=friend).count() == 1
        print(f"✅ 文字已保存，收到提示: {warning['warning']}")
        transaction.set_rollback(True)


def test_chat_errors_are_reported_not_saved():
    """
    Google 服务器繁忙（503）或其他意外错误：前端收到明确的错误事件，数据流正常结束，
    且不保存这轮失败的对话（以前会留下一条空回复）。
    """
    print("=== Testing Chat Errors ===")
    cases = [
        ('Google 服务器繁忙 503', server_busy_error(), 'service_unavailable'),
        ('其他意外错误', ValueError('boom'), 'chat_failed'),
    ]
    for label, error, expected_code in cases:
        with transaction.atomic():
            user, friend = _setup('tmp_chat_errors')
            response, events = _chat(user, friend, FakeGemini(fail_with=error))
            error_event = next((e for e in events if 'error' in e), None)
            assert error_event and error_event['code'] == expected_code, events
            assert not Message.objects.filter(friend=friend).exists()
            print(f"✅ {label}: 收到 {expected_code}，没有保存空回复")
            transaction.set_rollback(True)


def test_interrupted_reply_keeps_what_was_generated():
    """
    用户中途打断（发下一条、关窗口）：浏览器断开连接，服务器在发送下一段时停止。
    已经生成的部分要保存（刷新后能看到），而不是整条丢掉或存一条空回复。
    """
    print("=== Testing Interrupted Reply ===")
    with transaction.atomic():
        user, friend = _setup('tmp_chat_interrupted')
        with patch('web.services.agent_service._create_base_llm', lambda key: FakeGemini(reply='one two three four')):
            response = call_view(FriendChatView, 'post', user, {'friend_id': friend.id, 'message': 'hi'})
            chunks = iter(response.streaming_content)
            first = next(chunks).decode()
            assert 'one' in first, first
            # 相当于浏览器断开：服务器关闭回复的数据流（不用 response.close()，它还会关闭测试用的数据库连接）
            for close_stream in response._resource_closers:
                close_stream()
        message = Message.objects.get(friend=friend)
        assert message.output.strip() == 'one', repr(message.output)
        print(f"✅ 收到第一段后断开：保存了已生成的部分 {message.output.strip()!r}")
        transaction.set_rollback(True)


def test_chat_without_key():
    """没有保存 Key：直接返回 400 gemini_key_missing，不调用模型、不保存消息。"""
    print("=== Testing Chat Without Key ===")
    with transaction.atomic():
        user = User.objects.create_user(username='tmp_chat_nokey', password='x')
        character = Character.objects.create(author=user.userprofile, name='tmp')
        friend = Friend.objects.create(me=user.userprofile, character=character)
        fake = FakeGemini()
        with patch('web.services.agent_service._create_base_llm', lambda key: fake):
            response = call_view(FriendChatView, 'post', user, {'friend_id': friend.id, 'message': 'hi'})
        assert response.status_code == 400 and response.data['code'] == 'gemini_key_missing'
        assert not fake.calls and not Message.objects.filter(friend=friend).exists()
        print("✅ 400 gemini_key_missing，没有调用模型")
        transaction.set_rollback(True)


if __name__ == '__main__':
    test_plain_chat()
    test_photo_free_key_fails_with_reason()
    test_photo_success_saves_image()
    test_search_falls_back_without_search()
    test_search_suggestions_only_when_searched()
    test_voice_failure_is_reported()
    test_chat_errors_are_reported_not_saved()
    test_interrupted_reply_keeps_what_was_generated()
    test_chat_without_key()
