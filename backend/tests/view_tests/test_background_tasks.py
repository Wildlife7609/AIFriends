import os
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from unittest.mock import patch
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.files.storage import InMemoryStorage
from django.db import transaction
from django.test import override_settings
from django_tasks_db.models import DBTaskResult
from web.models.character import Character, CharacterDetail
from web.models.friend import Friend, Message
from web.services.chat_history_service import ChatHistoryService
from web.tasks import delete_storage_files, index_character_lore
from web.utils.gemini_key import save_user_gemini_key
from web.utils.vector_db import chunk_text
from web.views.create.character.update import CharacterUpdateView
from tests.helpers import FAKE_KEY, call_view, quota_error

# 测试默认用 ImmediateBackend（tests/run_all.py 设置 TASKS_IMMEDIATE）：任务在投递时当场执行
DATABASE_TASKS = {'default': {'BACKEND': 'django_tasks_db.DatabaseBackend'}}
# 20 段，每段约 390 字：超过一批（15 段），能测到"建到一半内容变了"
LONG_LORE = "\n".join(f"Chapter {i}. " + "Mika walks along the harbour at dawn. " * 10 for i in range(20))


class FakeVectorStore:
    """代替 web.utils.vector_db：记下存了哪些段、用了哪个 Key，不调用 Gemini、不写 LanceDB。"""

    def __init__(self, on_embed=None):
        self.stored: dict[int, list[str]] = {}
        self.keys: list[str] = []
        self.on_embed = on_embed  # 每次调用 embedding 时执行（模拟出错、或者中途改了内容）

    def delete_character_lore_index(self, character_id):
        self.stored.pop(character_id, None)

    def chunk_text(self, text):
        return chunk_text(text)

    def get_embeddings(self, texts, api_key):
        self.keys.append(api_key)
        if self.on_embed:
            self.on_embed()
        return [[1.0, 0.0] for _ in texts]

    def add_lore_chunks(self, character_id, chunks, vectors):
        self.stored[character_id] = list(chunks)


def _character(username, lore, with_key=True):
    author = User.objects.create_user(username=username, password='x')
    if with_key:
        save_user_gemini_key(author, FAKE_KEY)
    character = Character.objects.create(author=author.userprofile, name='tmp_character')
    CharacterDetail.objects.create(character=character, lore_text=lore)
    return author, character


def test_lore_indexing_task():
    """
    背景资料索引任务（worker 里执行的内容）：
    - 用作者本人的 Key，每段都存进向量库，状态变为 success。
    - 建到一半作者改了内容：停下，不存旧内容（新内容已经投递了新任务）。
    - Gemini 出错：状态变为 failed，并给出看得懂的原因。
    - 角色已被删除：直接跳过。
    """
    print("=== Testing Lore Indexing Task ===")
    with transaction.atomic():
        _, character = _character('tmp_task_lore', LONG_LORE)
        expected_chunks = chunk_text(LONG_LORE)
        assert len(expected_chunks) > 15, len(expected_chunks)

        store = FakeVectorStore()
        with patch('web.services.lore_service.vector_db', store):
            index_character_lore.enqueue(character.id)
        character.refresh_from_db()
        assert character.lore_status == 'success' and character.lore_status_at, character.lore_error
        assert store.stored[character.id] == expected_chunks
        assert store.keys and set(store.keys) == {FAKE_KEY}, store.keys
        print(f"✅ 成功: 用作者的 Key 存了 {len(expected_chunks)} 段，状态 success")

        def edit_lore():
            CharacterDetail.objects.filter(character=character).update(lore_text='edited while indexing')
        store = FakeVectorStore(on_embed=edit_lore)
        with patch('web.services.lore_service.vector_db', store):
            index_character_lore.enqueue(character.id)
        character.refresh_from_db()
        assert character.id not in store.stored and character.lore_status != 'success', character.lore_status
        print("✅ 建到一半内容变了: 停下，不存旧内容")

        def quota_exceeded():
            raise quota_error()
        with patch('web.services.lore_service.vector_db', FakeVectorStore(on_embed=quota_exceeded)):
            index_character_lore.enqueue(character.id)
        character.refresh_from_db()
        assert character.lore_status == 'failed' and 'quota' in character.lore_error.lower(), character.lore_error
        print(f"✅ Gemini 出错: failed，原因「{character.lore_error}」")

        with patch('web.services.lore_service.vector_db', FakeVectorStore()):
            index_character_lore.enqueue(character.id + 100000)
        print("✅ 角色已删除: 跳过")

        transaction.set_rollback(True)


def test_tasks_are_enqueued_in_the_same_transaction():
    """
    用真正的数据库队列（DatabaseBackend）检查投递：
    - 任务写在调用方的事务里：事务回滚，任务也一起撤销（不会删掉还在用的文件，也不会索引没保存的内容）。
    - 保存背景资料只投递一个任务，参数只有角色 ID：任务表里没有 API Key，也没有背景资料原文。
    """
    print("=== Testing Transactional Enqueue ===")
    with override_settings(TASKS=DATABASE_TASKS), transaction.atomic():
        author, character = _character('tmp_task_enqueue', 'old lore')
        before = DBTaskResult.objects.count()

        try:
            with transaction.atomic():
                index_character_lore.enqueue(character.id)
                assert DBTaskResult.objects.count() == before + 1
                raise RuntimeError('roll back')
        except RuntimeError:
            pass
        assert DBTaskResult.objects.count() == before
        print("✅ 事务回滚: 任务一起撤销")

        response = call_view(CharacterUpdateView, 'post', author, {'character_id': character.id, 'lore_text': 'secret plot'})
        assert response.status_code == 200, response.data
        tasks = list(DBTaskResult.objects.filter(task_path='web.tasks.index_character_lore'))
        assert len(tasks) == 1 and tasks[0].status == 'READY', tasks
        assert tasks[0].args_kwargs == {'args': [character.id], 'kwargs': {}}, tasks[0].args_kwargs
        character.refresh_from_db()
        assert character.lore_status == 'pending' and character.lore_status_at, character.lore_status
        print("✅ 保存背景资料: 投递 1 个任务，参数只有角色 ID（没有 Key 和原文），状态 pending")

        transaction.set_rollback(True)


def test_memory_update_task():
    """
    每聊 10 轮投递一次更新长期记忆的任务，执行时才去取聊天用户的 Key：
    - 用户没有 Key（比如刚删掉）：跳过，不报错。
    - 有 Key：用这个用户的 Key 更新记忆；不是第 10 轮时不投递。
    """
    print("=== Testing Memory Update Task ===")
    with transaction.atomic():
        user = User.objects.create_user(username='tmp_task_memory', password='x')
        character = Character.objects.create(author=user.userprofile, name='tmp_character')
        friend = Friend.objects.create(me=user.userprofile, character=character, message_count=9)
        calls = []

        def save_turn():
            ChatHistoryService.save_chat_to_db(
                friend=friend, user_message_text='I have a cat named Mochi', ai_response_text='Cute!',
                dumped_input='[]', final_usage={}, model_usage={},
            )

        with patch('web.services.memory_service.update_memory', lambda f, key: calls.append((f.id, key))):
            save_turn()  # 第 10 轮
            assert calls == [], calls
            print("✅ 没有 Key: 跳过")

            save_user_gemini_key(user, FAKE_KEY)
            save_turn()  # 第 11 轮
            assert calls == []
            Friend.objects.filter(id=friend.id).update(message_count=19)
            friend.message_count = 19
            save_turn()  # 第 20 轮
            assert calls == [(friend.id, FAKE_KEY)], calls
            print("✅ 有 Key: 第 20 轮用这个用户的 Key 更新记忆，其他轮不更新")

        transaction.set_rollback(True)


def test_file_cleanup_tasks():
    """
    删除记录后，存储里的文件由后台任务删除：
    - 删掉一段对话：其中的语音和照片文件都被删除。
    - 某个文件删除失败：继续删其他文件，最后任务报错（记为失败，日志里有文件名）。
    """
    print("=== Testing File Cleanup Tasks ===")
    storage = InMemoryStorage()
    with transaction.atomic(), patch('web.tasks.default_storage', storage):
        user = User.objects.create_user(username='tmp_task_files', password='x')
        character = Character.objects.create(author=user.userprofile, name='tmp_character')
        friend = Friend.objects.create(me=user.userprofile, character=character)
        audio = storage.save('audio_replies/a.wav', ContentFile(b'wav'))
        photo = storage.save('selfies/b.jpg', ContentFile(b'jpg'))
        text = Message.objects.create(friend=friend, user_message='hi', output='hello', audio_file=audio)
        Message.objects.create(friend=friend, reply_to=text, output=photo, message_type='image')

        friend.delete()
        assert not storage.exists(audio) and not storage.exists(photo)
        print("✅ 删除对话: 语音和照片文件都已删除")

        keep = storage.save('selfies/c.jpg', ContentFile(b'jpg'))
        real_delete = storage.delete

        def flaky_delete(name):
            if name == 'selfies/broken.jpg':
                raise OSError('storage unavailable')
            real_delete(name)
        storage.save('selfies/broken.jpg', ContentFile(b'jpg'))
        with patch.object(storage, 'delete', flaky_delete):
            try:
                delete_storage_files.call(['selfies/broken.jpg', keep])
                raise AssertionError('a failed delete must fail the task')
            except RuntimeError as e:
                assert 'selfies/broken.jpg' in str(e), e
        assert not storage.exists(keep)
        print("✅ 一个文件删除失败: 其他文件照常删除，任务报错")

        transaction.set_rollback(True)


if __name__ == '__main__':
    test_lore_indexing_task()
    test_tasks_are_enqueued_in_the_same_transaction()
    test_memory_update_task()
    test_file_cleanup_tasks()
