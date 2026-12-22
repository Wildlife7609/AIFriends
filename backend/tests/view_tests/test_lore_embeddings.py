import os
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from concurrent.futures import ThreadPoolExecutor
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from google.genai import types as google_types
from web.models.character import LoreStatus
from web.services import lore_service
from web.utils.vector_db import LoreVectorService


class FakeEmbeddingClient:
    """
    Behaves like the real gemini-embedding-2 API (checked against it on 2026-10-20):
    a list of plain strings counts as the parts of ONE content and returns one combined vector;
    a list of Content objects returns one vector per Content.
    """
    def __init__(self):
        self.models = self

    def embed_content(self, model, contents, config):
        if isinstance(contents, list) and all(isinstance(c, google_types.Content) for c in contents):
            texts = [c.parts[0].text for c in contents]
        else:
            texts = [' '.join(contents)]
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[float(len(t))] * 4) for t in texts])


class ShortEmbeddingClient(FakeEmbeddingClient):
    """Returns one vector too few, as a faulty API response would."""
    def embed_content(self, model, contents, config):
        response = super().embed_content(model, contents, config)
        response.embeddings = response.embeddings[:-1]
        return response


def test_lore_gets_one_vector_per_chunk():
    """
    背景资料按段建索引：每段都要拿到自己的向量。
    以前直接传字符串列表，模型把 15 段合成 1 个向量，每批只存了第 1 段，其余 14 段丢失。
    """
    print("=== Testing Lore Embeddings ===")
    service = LoreVectorService()
    chunks = ['Mika grew up in a seaside town.', 'Her father is a fisherman.', 'She has three orange cats.']

    with patch('web.utils.vector_db.gemini_client', lambda key: FakeEmbeddingClient()):
        vectors = service.get_embeddings(chunks, 'test-key')
    assert len(vectors) == 3, vectors
    assert [v[0] for v in vectors] == [float(len(c)) for c in chunks], vectors
    print("✅ 3 段文字: 拿到 3 个向量，且各自对应自己的那段")

    with patch('web.utils.vector_db.gemini_client', lambda key: ShortEmbeddingClient()):
        try:
            service.get_embeddings(chunks, 'test-key')
            raise AssertionError('a short response must not be accepted')
        except RuntimeError as e:
            assert 'Expected 3 embeddings, got 2' in str(e), e
    print("✅ 返回的向量数和段数对不上: 报错（索引标记为失败），不会存错位的数据")


def test_vector_db_thread_safe_lazy_init():
    """多线程并发首次访问 LoreVectorService.db 时只应初始化一次连接。"""
    service = LoreVectorService()
    connect_calls = []

    def fake_connect(path):
        time.sleep(0.02)
        conn = object()
        connect_calls.append(conn)
        return conn

    with patch('web.utils.vector_db.lancedb.connect', side_effect=fake_connect), \
         patch('web.utils.vector_db.os.makedirs'):
        with ThreadPoolExecutor(max_workers=8) as pool:
            conns = list(pool.map(lambda _: service.db, range(8)))

    assert len(connect_calls) == 1, f"Expected 1 lancedb.connect call, got {len(connect_calls)}"
    assert all(c is connect_calls[0] for c in conns), "All threads must receive the same db instance"


def test_vector_db_get_or_create_table_fast_path():
    """首次表不存在时使用 exist_ok=True 建表；表就绪后直接 open_table 不再重复查 table_names。"""
    service = LoreVectorService(table_name="character_lore")
    fake_db = MagicMock()
    fake_db.table_names.return_value = []
    fake_table = object()
    fake_db.open_table.return_value = fake_table
    service._db = fake_db

    t1 = service._get_or_create_table()
    t2 = service._get_or_create_table()

    assert t1 is fake_table and t2 is fake_table
    fake_db.table_names.assert_called_once()
    fake_db.create_table.assert_called_once()
    _, kwargs = fake_db.create_table.call_args
    assert kwargs.get('exist_ok') is True, kwargs
    assert fake_db.open_table.call_count == 2


def test_lore_run_indexing_preserves_old_index_on_failure():
    """计算新向量中途失败时，不能先删除已有旧索引。"""
    fake_char = SimpleNamespace(author=SimpleNamespace(user=SimpleNamespace()))
    qs = MagicMock()
    qs.filter.return_value.first.return_value = fake_char

    with patch.object(lore_service, '_current_lore', return_value='Paragraph one.\nParagraph two.'), \
         patch.object(lore_service.Character.objects, 'select_related', return_value=qs), \
         patch.object(lore_service, '_set_status') as mock_set_status, \
         patch.object(lore_service.vector_db, 'get_embeddings', side_effect=RuntimeError('API timeout')), \
         patch.object(lore_service.vector_db, 'delete_character_lore_index') as mock_delete, \
         patch.object(lore_service.vector_db, 'add_lore_chunks') as mock_add:
        lore_service.run_indexing(7, api_key='fake-key')

    mock_delete.assert_not_called()
    mock_add.assert_not_called()
    last_call = mock_set_status.call_args_list[-1]
    assert last_call.args[0] == 7 and last_call.args[1] == LoreStatus.FAILED, last_call


def test_lore_run_indexing_computes_before_delete_and_handles_empty_lore():
    """正常建索引顺序应为 get_embeddings -> delete -> add；清空 lore 时直接删索引且不调 embedding。"""
    fake_char = SimpleNamespace(author=SimpleNamespace(user=SimpleNamespace()))
    qs = MagicMock()
    qs.filter.return_value.first.return_value = fake_char
    events = []

    def fake_embed(chunks, key):
        events.append('embed')
        return [[0.1] * 4 for _ in chunks]

    with patch.object(lore_service, '_current_lore', return_value='A seaside town.'), \
         patch.object(lore_service.Character.objects, 'select_related', return_value=qs), \
         patch.object(lore_service, '_set_status') as mock_set_status, \
         patch.object(lore_service.vector_db, 'get_embeddings', side_effect=fake_embed), \
         patch.object(lore_service.vector_db, 'delete_character_lore_index', side_effect=lambda cid: events.append('delete')), \
         patch.object(lore_service.vector_db, 'add_lore_chunks', side_effect=lambda cid, c, v: events.append('add')):
        lore_service.run_indexing(8, api_key='fake-key')

    assert events == ['embed', 'delete', 'add'], f"Unexpected call order: {events}"
    assert mock_set_status.call_args_list[-1].args[:2] == (8, LoreStatus.SUCCESS)

    # 清空背景资料：不调 get_embeddings / add_lore_chunks，直接删除旧索引
    events.clear()
    with patch.object(lore_service, '_current_lore', return_value='   '), \
         patch.object(lore_service.Character.objects, 'select_related', return_value=qs), \
         patch.object(lore_service, '_set_status') as mock_set_status, \
         patch.object(lore_service.vector_db, 'get_embeddings', side_effect=fake_embed), \
         patch.object(lore_service.vector_db, 'delete_character_lore_index', side_effect=lambda cid: events.append('delete')), \
         patch.object(lore_service.vector_db, 'add_lore_chunks', side_effect=lambda cid, c, v: events.append('add')):
        lore_service.run_indexing(8, api_key='fake-key')

    assert events == ['delete'], f"Unexpected events for empty lore: {events}"
    assert mock_set_status.call_args_list[-1].args[:2] == (8, LoreStatus.SUCCESS)
