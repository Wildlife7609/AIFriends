import os
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from types import SimpleNamespace
from unittest.mock import patch
from google.genai import types as google_types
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
