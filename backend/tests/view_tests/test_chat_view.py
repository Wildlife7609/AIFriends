import json
import os
import threading
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from unittest.mock import patch
from django.contrib.auth.models import User
from django.core.files.storage import InMemoryStorage
from django.db import transaction
from django.test import override_settings
from web import realtime
from web.models.character import Character, CharacterDetail
from web.models.friend import Friend, Message, MessageStatus
from web.services import photo_service
from web.services.agent_service import AgentService
from web.services.chat_history_service import start_photo, start_turn
from web.utils.gemini_key import save_user_gemini_key
from web.views.friend import CheckImageView, FriendChatView, GetHistoryView
from tests.helpers import (
    FAKE_KEY, FAKE_IMAGE_BYTES, FAKE_SEARCH_SUGGESTIONS, FakeGemini, FakeGenaiClient,
    free_tier_image_error, server_busy_error, call_view, sse_events,
)


def _setup(username):
    user = User.objects.create_user(username=username, password='x')
    save_user_gemini_key(user, FAKE_KEY)
    character = Character.objects.create(author=user.userprofile, name='tmp_chat_character')
    CharacterDetail.objects.filter(character=character).update(prompt='You are a test character.', image_prompt='test look')
    return user, Friend.objects.create(me=user.userprofile, character=character)


def _chat(user, friend, fake, **flags):
    with patch('web.services.agent_service._create_base_llm', lambda key: fake):
        response = call_view(FriendChatView, 'post', user, {'friend_id': friend.id, 'message': 'hi', **flags})
        return response, sse_events(response)


def test_plain_chat():
    """普通聊天：流式返回带 type 的 content 和 meta，保存一条 DONE 消息，不调用任何工具、不联网。"""
    print("=== Testing Plain Chat ===")
    with transaction.atomic():
        user, friend = _setup('tmp_chat_plain')
        fake = FakeGemini(reply='nice to meet you')
        response, events = _chat(user, friend, fake)

        assert all('type' in e for e in events), events
        text = ''.join(e['content'] for e in events if e['type'] == 'content').strip()
        assert response.status_code == 200 and text == 'nice to meet you', (response.status_code, text)
        assert any(e['type'] == 'meta' for e in events)
        assert not any(e['type'] in ('error', 'warning') for e in events), events
        msg = Message.objects.get(friend=friend)
        assert msg.status == MessageStatus.DONE
        assert fake.calls[0]['tool_choice'] is None and not fake.calls[0]['with_search']
        assert 'You cannot send a photo' in fake.calls[0]['system']
        print("✅ 流式文字 + meta 正常，所有事件都有 type，保存 1 条 DONE 消息")
        transaction.set_rollback(True)


def test_photo_free_key_fails_with_reason():
    """
    点了 📷 但 Key 是免费版：强制调用 generate_selfie，Google 立刻拒绝。
    文字回复结束前就已失败，所以直接随回复发出 warning，不发 image_pending（前端不会闪一下"正在拍照"）。
    """
    print("=== Testing Photo With Free Key ===")
    with transaction.atomic():
        user, friend = _setup('tmp_chat_photo_free')
        fake = FakeGemini(reply='here is my photo')
        with patch('web.services.photo_service.gemini_client', lambda key: FakeGenaiClient(error=free_tier_image_error())):
            response, events = _chat(user, friend, fake, photo=True)
        assert fake.calls[0]['tool_choice'] == 'generate_selfie'
        print(f"✅ 第一次调用被强制要求拍照（tool_choice={fake.calls[0]['tool_choice']}）")

        assert not any(e['type'] == 'image_pending' for e in events), events
        warning = next(e for e in events if e['type'] == 'warning')
        assert warning['code'] == 'gemini_paid_required', warning
        print("✅ 没有 image_pending，回复里直接带上原因: gemini_paid_required")
        transaction.set_rollback(True)


def test_photo_slow_failure_is_polled():
    """生图在文字回复结束后才失败：前端收到 image_pending，随后 check_image 返回失败原因。"""
    print("=== Testing Photo Failing After The Reply ===")
    with transaction.atomic():
        user, friend = _setup('tmp_chat_photo_slow_fail')
        fake = FakeGemini(reply='here is my photo')
        deferred = []

        # 暂缓执行生图任务，模拟"文字回复发完时，照片还在生成中"
        with patch('web.realtime.submit', lambda fn, *args: deferred.append((fn, args))):
            response, events = _chat(user, friend, fake, photo=True)

        pending = next(e for e in events if e['type'] == 'image_pending')
        assert not any(e['type'] == 'warning' for e in events), events
        assert len(deferred) == 1
        print("✅ 文字回复结束时还没出结果: 前端收到 image_pending")

        # 此时 check_image 仍是 pending
        data = call_view(CheckImageView, 'get', user, query={'parent_message_id': pending['parent_message_id']}).data
        assert data['result'] is True and data['status'] == 'pending', data

        # 生图任务执行并失败
        fn, args = deferred[0]
        with patch('web.services.photo_service.gemini_client', lambda key: FakeGenaiClient(error=free_tier_image_error())):
            fn(*args)

        data = call_view(CheckImageView, 'get', user, query={'parent_message_id': pending['parent_message_id']}).data
        assert data['result'] is True and data['status'] == 'failed' and data['code'] == 'gemini_paid_required', data
        print("✅ check_image 返回 failed: gemini_paid_required")

        # 验证 FriendChatView 流前 400 ValidationError 经 SSERenderer 渲染后仍是合法 JSON
        bad_resp = call_view(FriendChatView, 'post', user, data={'friend_id': friend.id, 'message': '   '})
        bad_resp.render()
        assert bad_resp.status_code == 400
        bad_payload = json.loads(bad_resp.content)
        assert bad_payload == {
            'result': False,
            'code': 'validation_error',
            'msg': 'message is required.',
            'details': {'message': ['message is required.']},
        }, bad_payload
        transaction.set_rollback(True)


def test_photo_success_saves_image():
    """生图成功：用 Flash-Lite 按"生图描述 + 场景"生成 3:4 的图，存入存储，并把照片记录改为 DONE。"""
    print("=== Testing Photo Success ===")
    with transaction.atomic():
        user, friend = _setup('tmp_chat_photo_ok')
        parent = Message.objects.create(friend=friend, user_message='📷', output='here you go')
        photo = start_photo(parent)
        storage = InMemoryStorage()
        genai_client = FakeGenaiClient(image=FAKE_IMAGE_BYTES)
        with patch('web.services.photo_service.gemini_client', lambda key: genai_client), \
                patch('web.services.photo_service.default_storage', storage):
            photo_service.generate(photo.id, 'on a beach', FAKE_KEY)

        photo.refresh_from_db()
        assert photo.status == MessageStatus.DONE and storage.exists(photo.image_file), (photo.status, photo.image_file)
        assert photo.output == '', photo.output
        call = genai_client.calls[0]
        assert call['model'] == 'gemini-3.1-flash-lite-image', call['model']
        assert call['contents'] == 'test look, on a beach.' and call['config'].image_config.aspect_ratio == '3:4', call
        print(f"✅ 图片已保存（{photo.image_file}），状态 DONE")
        transaction.set_rollback(True)


def test_unfinished_and_failed_records_excluded_from_history_and_context():
    """
    生成中的对话轮次、以及生成中或失败的照片记录：
    - 不会出现在聊天历史（GetHistoryView）里；
    - 不会进入模型上下文（AgentService.get_initial_messages），避免模型看到空回复或误以为发了图。
    """
    print("=== Testing Exclusion of Unfinished/Failed Records ===")
    with transaction.atomic():
        user, friend = _setup('tmp_chat_exclude')
        done_turn = Message.objects.create(friend=friend, user_message='hello', output='hi there', status=MessageStatus.DONE)
        # 挂一条失败的照片记录
        Message.objects.create(
            friend=friend, reply_to=done_turn, user_message='', output='',
            message_type='image', status=MessageStatus.FAILED, error_code='image_failed', error_msg='oops',
        )
        # 再建一条还在生成中的对话轮次
        start_turn(friend, 'still typing...')

        history_resp = call_view(GetHistoryView, 'get', user, query={'friend_id': friend.id}).data
        assert len(history_resp['messages']) == 1, history_resp
        assert history_resp['messages'][0]['id'] == done_turn.id
        assert history_resp['messages'][0]['replies'] == [], history_resp['messages'][0]['replies']
        print("✅ GetHistoryView: 排除了生成中的轮次和失败的照片")

        agent = AgentService(friend=friend, user_message_text='next', api_key=FAKE_KEY)
        initial = agent.get_initial_messages()
        history_text = '\n'.join(m.content for m in initial[1:])  # 跳过第 0 条系统提示（里面本身引用了规则文本）
        assert 'still typing...' not in history_text, history_text
        assert 'You shared a photo' not in history_text, history_text
        assert 'hi there' in history_text
        print("✅ AgentService 上下文: 排除了生成中的轮次，且不会误报发过照片")
        transaction.set_rollback(True)


def test_search_falls_back_without_search():
    """开着 🌐 但搜索不可用（免费 Key 返回 429）：改为不联网回答，并提示原因，对话照常保存。"""
    print("=== Testing Web Search Fallback ===")
    with transaction.atomic():
        user, friend = _setup('tmp_chat_search')
        fake = FakeGemini(reply='I could not look it up', search_fails=True)
        response, events = _chat(user, friend, fake, search=True)

        text = ''.join(e['content'] for e in events if e['type'] == 'content').strip()
        warning = next((e for e in events if e['type'] == 'warning'), None)
        assert text == 'I could not look it up' and warning and warning['code'] == 'gemini_search_unavailable', events
        assert fake.calls[0]['with_search'] and not fake.calls[1]['with_search']
        assert "can't check that right now" in fake.calls[1]['system']
        assert Message.objects.filter(friend=friend, status=MessageStatus.DONE).count() == 1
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
            suggestions = next((e['html'] for e in events if e['type'] == 'search_suggestions'), None)
            assert suggestions == expected and not any(e['type'] == 'warning' for e in events), events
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

        with patch('web.services.chat_stream.synthesize_audio_stream', busy_tts):
            response, events = _chat(user, friend, FakeGemini(reply='hello'), voice_enabled=True)
        warning = next((e for e in events if e['type'] == 'warning'), None)
        assert warning and warning['code'] == 'service_unavailable' and warning['msg'].startswith('No voice'), events
        assert Message.objects.filter(friend=friend, status=MessageStatus.DONE).count() == 1
        print(f"✅ 文字已保存，收到提示: {warning['msg']}")
        transaction.set_rollback(True)


def test_voice_cut_off_keeps_no_partial_file():
    """
    语音播出一部分后中断（如 Google 504 超时）：不保存半截的语音文件，提示可以点 Play Voice 重新生成整句。
    以前会把半截和重试的整句拼在一起，存成这条消息的语音。
    """
    print("=== Testing Voice Cut Off ===")
    with transaction.atomic():
        user, friend = _setup('tmp_chat_voice_cut')

        def cut_off_tts(*args, **kwargs):
            yield b'\x00\x01' * 100, 'pcm'
            raise server_busy_error()

        with patch('web.services.chat_stream.synthesize_audio_stream', cut_off_tts):
            response, events = _chat(user, friend, FakeGemini(reply='hello'), voice_enabled=True)
        assert any(e['type'] == 'audio' for e in events), events
        warning = next((e for e in events if e['type'] == 'warning'), None)
        assert warning and warning['msg'].startswith('Voice cut off'), events
        meta = next(e['meta'] for e in events if e['type'] == 'meta')
        assert meta['audio_url'] == '', meta
        assert not Message.objects.get(friend=friend).audio_file
        print(f"✅ 没有保存半截语音，消息照常有 id，收到提示: {warning['msg']}")
        transaction.set_rollback(True)


def test_chat_errors_are_reported_not_saved():
    """
    Google 服务器繁忙（503）或其他意外错误：前端收到明确的 error 事件，数据流正常结束，
    且删除这轮预先创建的记录（不留下空回复）。
    """
    print("=== Testing Chat Errors ===")
    cases = [
        ('Google 服务器繁忙 503', server_busy_error(), 'service_unavailable'),
        ('其他意外错误', ValueError('boom'), 'internal_error'),
    ]
    for label, error, expected_code in cases:
        with transaction.atomic():
            user, friend = _setup('tmp_chat_errors')
            response, events = _chat(user, friend, FakeGemini(fail_with=error))
            error_event = next((e for e in events if e['type'] == 'error'), None)
            assert error_event and error_event['code'] == expected_code, events
            assert error_event['msg'].endswith("This message wasn't saved, so please send it again."), error_event
            assert not Message.objects.filter(friend=friend).exists()
            print(f"✅ {label}: 收到 {expected_code}，已删掉空记录")
            transaction.set_rollback(True)


def test_interrupted_reply_keeps_what_was_generated():
    """
    用户中途打断（发下一条、关窗口）：浏览器断开连接，服务器在发送下一段时停止。
    已经生成的部分要保存为 DONE（刷新后能看到），而不是整条丢掉或一直停在 GENERATING。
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
        assert message.status == MessageStatus.DONE and message.output.strip() == 'one', (message.status, message.output)
        print(f"✅ 收到第一段后断开：保存为 DONE，保留已生成的部分 {message.output.strip()!r}")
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


def test_realtime_thread_pool_runs_photo_generation():
    """
    真实线程池测试（REALTIME_IMMEDIATE=False，走和线上完全一样的 ThreadPoolExecutor 路径）：
    - 单个任务抛出未捕获异常时，线程池不崩溃，后续任务照常运行。
    - 照片生成真正在子线程里运行，能正常读写 SQLite，把记录更新为 DONE 并落盘图片。
    （这里不包 transaction.atomic 回滚，而是真正提交并在 finally 里删掉临时用户，确保子线程能看到记录。）
    """
    print("=== Testing Realtime Thread Pool ===")
    User.objects.filter(username='tmp_chat_realtime_pool').delete()
    user, friend = _setup('tmp_chat_realtime_pool')
    storage = InMemoryStorage()
    try:
        turn = start_turn(friend, '📷')
        photo = start_photo(turn)

        main_tid = threading.get_ident()
        worker_tids = []
        crash_done = threading.Event()
        photo_done = threading.Event()

        def crashing_job():
            try:
                raise RuntimeError("simulated worker crash")
            finally:
                crash_done.set()

        real_generate = photo_service.generate

        def tracked_generate(*args):
            worker_tids.append(threading.get_ident())
            try:
                real_generate(*args)
            finally:
                photo_done.set()

        with override_settings(REALTIME_IMMEDIATE=False), \
                patch('web.services.photo_service.gemini_client', lambda key: FakeGenaiClient(image=FAKE_IMAGE_BYTES)), \
                patch('web.services.photo_service.default_storage', storage):
            realtime.submit(crashing_job)
            assert crash_done.wait(timeout=5), "crashing job did not run"

            realtime.submit(tracked_generate, photo.id, 'at a cozy cafe', FAKE_KEY)
            assert photo_done.wait(timeout=5), "photo job did not finish in worker thread"

        assert worker_tids and worker_tids[0] != main_tid, (main_tid, worker_tids)
        photo.refresh_from_db()
        assert photo.status == MessageStatus.DONE and storage.exists(photo.image_file), (photo.status, photo.image_file)
        print(f"✅ 真实线程池在子线程完成生图并写库（{photo.image_file}），前置异常未影响线程池")
    finally:
        with patch('web.tasks.default_storage', storage), \
                patch('web.tasks.vector_db.delete_character_lore_index'):
            user.delete()


if __name__ == '__main__':
    test_plain_chat()
    test_photo_free_key_fails_with_reason()
    test_photo_slow_failure_is_polled()
    test_photo_success_saves_image()
    test_unfinished_and_failed_records_excluded_from_history_and_context()
    test_search_falls_back_without_search()
    test_search_suggestions_only_when_searched()
    test_voice_failure_is_reported()
    test_voice_cut_off_keeps_no_partial_file()
    test_chat_errors_are_reported_not_saved()
    test_interrupted_reply_keeps_what_was_generated()
    test_chat_without_key()
    test_realtime_thread_pool_runs_photo_generation()
