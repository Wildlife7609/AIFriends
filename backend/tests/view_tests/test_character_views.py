import os
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from datetime import timedelta
from unittest.mock import patch
from django.contrib.auth.models import User
from django.db import transaction
from django.utils.timezone import now
from web.models.character import Character, CharacterDetail, LORE_MAX_CHARS
from web.services import lore_service
from web.views.create.character.create import CharacterCreateView
from web.views.create.character.get_single import CharacterGetSingleView
from web.views.create.character.update import CharacterUpdateView
from tests.helpers import call_view


def _setup():
    author = User.objects.create_user(username='tmp_char_author', password='x')
    other = User.objects.create_user(username='tmp_char_other', password='x')
    character = Character.objects.create(author=author.userprofile, name='tmp_character', lore_status='success')
    CharacterDetail.objects.create(character=character, prompt='secret prompt', lore_text='old lore')
    return author, other, character


def test_get_single():
    """
    测试 CharacterGetSingleView：
    - 作者能拿到完整设定（包括人设 prompt 和背景资料）。
    - only_status=true 只返回索引状态，不返回设定内容。
    - 其他用户拿不到别人的角色设定（404）。
    """
    print("=== Testing Character Get Single ===")
    with transaction.atomic():
        author, other, character = _setup()

        data = call_view(CharacterGetSingleView, 'get', author, query={'character_id': character.id}).data
        assert data['result'] and data['data']['prompt'] == 'secret prompt' and data['data']['lore_text'] == 'old lore'
        print("✅ 作者: 能拿到完整设定")

        data = call_view(CharacterGetSingleView, 'get', author, query={'character_id': character.id, 'only_status': 'true'}).data
        assert set(data['data']) == {'id', 'lore_status', 'lore_error'}, data['data']
        print("✅ only_status=true: 只返回索引状态")

        response = call_view(CharacterGetSingleView, 'get', other, query={'character_id': character.id})
        assert response.status_code == 404
        print("✅ 其他用户: 404，拿不到别人的人设")

        transaction.set_rollback(True)


SCHEDULE = 'web.services.lore_service.schedule_indexing'


def test_update_lore_schedules_indexing():
    """
    测试修改背景资料：
    - 内容改变时，投递重新索引的任务（任务执行时用作者本人的 Key，见 test_background_tasks）。
    - 内容没变时不重复建立索引；但上次索引失败时会重试。
    - 其他用户不能修改别人的角色。
    """
    print("=== Testing Character Lore Update ===")
    with transaction.atomic():
        author, other, character = _setup()
        indexed = []
        with patch(SCHEDULE, indexed.append):
            response = call_view(CharacterUpdateView, 'post', author, {'character_id': character.id, 'lore_text': 'new lore'})
            assert response.status_code == 200, response.data
            assert indexed == [character.id], indexed
            assert CharacterDetail.objects.get(character=character).lore_text == 'new lore'
            print("✅ 内容改变: 投递重新索引的任务")

            Character.objects.filter(id=character.id).update(lore_status='success')
            call_view(CharacterUpdateView, 'post', author, {'character_id': character.id, 'lore_text': 'new lore'})
            assert len(indexed) == 1
            print("✅ 内容没变: 不重复建立索引")

            Character.objects.filter(id=character.id).update(lore_status='failed')
            call_view(CharacterUpdateView, 'post', author, {'character_id': character.id, 'lore_text': 'new lore'})
            assert len(indexed) == 2
            print("✅ 上次索引失败: 原样保存会重试")

            response = call_view(CharacterUpdateView, 'post', other, {'character_id': character.id, 'lore_text': 'hacked'})
            assert response.status_code == 404 and len(indexed) == 2
            assert CharacterDetail.objects.get(character=character).lore_text == 'new lore'
            print("✅ 其他用户: 404，不能修改别人的角色")

        transaction.set_rollback(True)


def test_interrupted_indexing_can_be_retried():
    """
    worker 在建索引时被杀（部署、OOM），状态会停在 indexing/pending：
    - 超过 STALE_AFTER 没有进展：编辑页看到 failed 和原因（前端停止轮询、显示 Retry），原样保存会重新索引。
    - 还在正常进行：照常显示 indexing，原样保存不会重复索引。
    - 没有背景资料的角色一直是 pending、没有时间戳：不算中断。
    - 加时间戳之前就卡在 indexing 的旧数据：算中断。
    """
    print("=== Testing Interrupted Lore Indexing ===")
    with transaction.atomic():
        author, _, character = _setup()
        status_of = lambda: call_view(CharacterGetSingleView, 'get', author,
                                      query={'character_id': character.id, 'only_status': 'true'}).data['data']
        indexed = []
        with patch(SCHEDULE, indexed.append):
            Character.objects.filter(id=character.id).update(
                lore_status='indexing', lore_status_at=now() - lore_service.STALE_AFTER - timedelta(minutes=1))
            data = status_of()
            assert data['lore_status'] == 'failed' and data['lore_error'] == lore_service.INTERRUPTED_MSG, data
            call_view(CharacterUpdateView, 'post', author, {'character_id': character.id, 'lore_text': 'old lore'})
            assert indexed == [character.id], indexed
            print("✅ 长时间没有进展: 显示 failed，原样保存会重新索引")

            Character.objects.filter(id=character.id).update(lore_status='indexing', lore_status_at=now() - timedelta(minutes=1))
            assert status_of()['lore_status'] == 'indexing'
            call_view(CharacterUpdateView, 'post', author, {'character_id': character.id, 'lore_text': 'old lore'})
            assert len(indexed) == 1
            print("✅ 正常进行中: 显示 indexing，原样保存不重复索引")

            Character.objects.filter(id=character.id).update(lore_status='pending', lore_status_at=None)
            assert status_of()['lore_status'] == 'pending'
            print("✅ 没有背景资料（pending、没有时间戳）: 不算中断")

            Character.objects.filter(id=character.id).update(lore_status='indexing', lore_status_at=None)
            assert status_of()['lore_status'] == 'failed'
            print("✅ 旧数据卡在 indexing: 算中断")

        transaction.set_rollback(True)


def test_update_can_clear_optional_fields():
    """
    作者清空可选的一栏（生图描述、开场白、标签、背景资料）后保存：数据库里也要清空。
    以前编辑页不发送空字符串，后端收不到这个字段，就保留了旧内容。
    """
    print("=== Testing Clearing Optional Fields ===")
    with transaction.atomic():
        author, _, character = _setup()
        Character.objects.filter(id=character.id).update(greeting='hi', tags='a,b')
        CharacterDetail.objects.filter(character=character).update(image_prompt='white hair')
        indexed = []
        with patch(SCHEDULE, indexed.append):
            response = call_view(CharacterUpdateView, 'post', author, {
                'character_id': character.id, 'image_prompt': '', 'greeting': '', 'tags': '', 'lore_text': '',
            })
        assert response.status_code == 200, response.data
        character.refresh_from_db()
        detail = CharacterDetail.objects.get(character=character)
        assert (detail.image_prompt, character.greeting, character.tags, detail.lore_text) == ('', '', '', ''), detail
        assert indexed == [character.id], indexed
        print("✅ 发送空字符串: 生图描述、开场白、标签、背景资料都被清空，旧的背景资料索引会被删除")

        transaction.set_rollback(True)


def test_lore_length_limit():
    """
    背景资料的长度上限（LORE_MAX_CHARS）由后端把关，前端只是提示：
    - 创建角色时超长：400，不建角色、不建索引。
    - 修改角色时提交新的超长资料：400，什么都不改（同一次请求里的其他字段也不改）。
    - 刚好等于上限：可以保存。
    - 上限出现之前存下的超长资料原样提交：不受影响，作者仍然能修改角色的其他字段。
    """
    print("=== Testing Lore Length Limit ===")
    too_long = 'x' * (LORE_MAX_CHARS + 1)
    with transaction.atomic():
        author, _, character = _setup()
        indexed = []
        with patch(SCHEDULE, indexed.append):

            count_before = Character.objects.count()
            response = call_view(CharacterCreateView, 'post', author, {
                'name': 'too long', 'profile': 'p', 'lore_text': too_long,
            })
            assert response.status_code == 400 and 'Lore is too long' in response.data['msg'], response.data
            assert Character.objects.count() == count_before and indexed == []
            print("✅ 创建时超长: 400，不建角色")

            response = call_view(CharacterUpdateView, 'post', author, {
                'character_id': character.id, 'name': 'renamed', 'lore_text': too_long,
            })
            assert response.status_code == 400 and 'Lore is too long' in response.data['msg'], response.data
            character.refresh_from_db()
            assert character.name == 'tmp_character' and indexed == []
            assert CharacterDetail.objects.get(character=character).lore_text == 'old lore'
            print("✅ 修改时提交新的超长资料: 400，什么都不改")

            at_limit = 'y' * LORE_MAX_CHARS
            response = call_view(CharacterUpdateView, 'post', author, {
                'character_id': character.id, 'lore_text': at_limit,
            })
            assert response.status_code == 200, response.data
            assert indexed == [character.id]
            print("✅ 刚好等于上限: 可以保存")

            # 模拟上限出现之前就存下的超长资料
            CharacterDetail.objects.filter(character=character).update(lore_text=too_long)
            Character.objects.filter(id=character.id).update(lore_status='success')
            response = call_view(CharacterUpdateView, 'post', author, {
                'character_id': character.id, 'name': 'renamed', 'lore_text': too_long,
            })
            assert response.status_code == 200, response.data
            character.refresh_from_db()
            assert character.name == 'renamed' and len(indexed) == 1
            print("✅ 已有的超长资料原样提交: 不受影响，其他字段照常修改")

        transaction.set_rollback(True)


if __name__ == '__main__':
    test_get_single()
    test_update_lore_schedules_indexing()
    test_interrupted_indexing_can_be_retried()
    test_update_can_clear_optional_fields()
    test_lore_length_limit()
