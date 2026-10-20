import os
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from unittest.mock import patch
from django.contrib.auth.models import User
from django.db import transaction
from django.test import TestCase
from web.models.character import Character, CharacterDetail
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


def test_update_lore_triggers_index_with_author_key():
    """
    测试修改背景资料：
    - 内容改变时，用作者的 Key 重新建立索引。
    - 内容没变时不重复建立索引；但上次索引失败时会重试。
    - 其他用户不能修改别人的角色。
    """
    print("=== Testing Character Lore Update ===")
    with transaction.atomic():
        author, other, character = _setup()
        indexed = []
        with patch('web.views.create.character.update.index_character_lore_for_author',
                   lambda cid, text, user: indexed.append((cid, text, user.username))):

            with TestCase.captureOnCommitCallbacks() as callbacks:
                response = call_view(CharacterUpdateView, 'post', author, {'character_id': character.id, 'lore_text': 'new lore'})
            assert response.status_code == 200, response.data
            # 索引线程用自己的数据库连接读背景资料：提交前启动会读到旧内容，然后放弃，状态一直停在 pending
            assert indexed == [], "indexing must wait for the commit"
            for callback in callbacks:
                callback()
            assert indexed == [(character.id, 'new lore', 'tmp_char_author')], indexed
            assert CharacterDetail.objects.get(character=character).lore_text == 'new lore'
            print("✅ 内容改变: 用作者本人的 Key 重新建立索引")

            Character.objects.filter(id=character.id).update(lore_status='success')
            with TestCase.captureOnCommitCallbacks(execute=True):
                call_view(CharacterUpdateView, 'post', author, {'character_id': character.id, 'lore_text': 'new lore'})
            assert len(indexed) == 1
            print("✅ 内容没变: 不重复建立索引")

            Character.objects.filter(id=character.id).update(lore_status='failed')
            with TestCase.captureOnCommitCallbacks(execute=True):
                call_view(CharacterUpdateView, 'post', author, {'character_id': character.id, 'lore_text': 'new lore'})
            assert len(indexed) == 2
            print("✅ 上次索引失败: 原样保存会重试")

            response = call_view(CharacterUpdateView, 'post', other, {'character_id': character.id, 'lore_text': 'hacked'})
            assert response.status_code == 404 and len(indexed) == 2
            assert CharacterDetail.objects.get(character=character).lore_text == 'new lore'
            print("✅ 其他用户: 404，不能修改别人的角色")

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
        with patch('web.views.create.character.update.index_character_lore_for_author',
                   lambda cid, text, user: indexed.append(text)):
            with TestCase.captureOnCommitCallbacks(execute=True):
                response = call_view(CharacterUpdateView, 'post', author, {
                    'character_id': character.id, 'image_prompt': '', 'greeting': '', 'tags': '', 'lore_text': '',
                })
        assert response.status_code == 200, response.data
        character.refresh_from_db()
        detail = CharacterDetail.objects.get(character=character)
        assert (detail.image_prompt, character.greeting, character.tags, detail.lore_text) == ('', '', '', ''), detail
        assert indexed == [''], indexed
        print("✅ 发送空字符串: 生图描述、开场白、标签、背景资料都被清空，旧的背景资料索引会被删除")

        transaction.set_rollback(True)


if __name__ == '__main__':
    test_get_single()
    test_update_lore_triggers_index_with_author_key()
    test_update_can_clear_optional_fields()
