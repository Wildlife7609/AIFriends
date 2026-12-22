"""
LanceDB 向量库的适配层：切段、调用 embedding、存取和删除向量。
只管"怎么存"，不管业务状态；换向量库时只需要改这个文件。
"""
import os
import re
import threading
import lancedb
import pyarrow as pa
from django.conf import settings
import logging
from google.genai import types as google_types
from web.utils.ai_models import EMBEDDING_MODEL
from web.utils.gemini_key import gemini_client

logger = logging.getLogger('chat')

class LoreVectorService:
    def __init__(self, table_name="character_lore", dimension=768, chunk_size=400):
        self.table_name = table_name
        self.dimension = dimension
        self.chunk_size = chunk_size
        if getattr(settings, 'USE_GCS', False):
            bucket_name = getattr(settings, 'GS_BUCKET_NAME', 'aifriends-storage')
            self.db_path = f"gs://{bucket_name}/lancedb"
        else:
            self.db_path = os.path.join(settings.BASE_DIR, 'lancedb')
        self._db = None
        self._table_ready = False
        self._lock = threading.RLock()

    @property
    def db(self):
        """Lazy loader for LanceDB database connection (thread-safe)."""
        if self._db is None:
            with self._lock:
                if self._db is None:
                    if not self.db_path.startswith("gs://"):
                        os.makedirs(self.db_path, exist_ok=True)
                    self._db = lancedb.connect(self.db_path)
        return self._db

    def _get_or_create_table(self):
        """Retrieve table reference, or create it using pyarrow schema if not exists."""
        if self._table_ready:
            return self.db.open_table(self.table_name)
        with self._lock:
            if not self._table_ready:
                if self.table_name not in self.db.table_names():
                    schema = pa.schema([
                        pa.field("character_id", pa.int64()),
                        pa.field("text", pa.string()),
                        pa.field("vector", pa.list_(pa.float32(), self.dimension))
                    ])
                    self.db.create_table(self.table_name, schema=schema, exist_ok=True)
                self._table_ready = True
        return self.db.open_table(self.table_name)

    @staticmethod
    def chunk_text(text: str, chunk_size: int = 400) -> list[str]:
        """Segment raw text semantically into small pieces fitting within chunk_size."""
        if not text or not text.strip():
            return []
        
        paragraphs = text.split('\n')
        chunks = []
        current_chunk = ""
        
        for p in paragraphs:
            p = p.strip()
            if not p:
                continue
            if len(current_chunk) + len(p) <= chunk_size:
                current_chunk = f"{current_chunk}\n{p}" if current_chunk else p
            else:
                if current_chunk:
                    chunks.append(current_chunk)
                if len(p) > chunk_size:
                    sentences = re.split(r'(?<=[。！？\n])', p)
                    curr_sub = ""
                    for s in sentences:
                        s = s.strip()
                        if not s:
                            continue
                        if len(curr_sub) + len(s) <= chunk_size:
                            curr_sub += s
                        else:
                            if curr_sub:
                                chunks.append(curr_sub)
                            curr_sub = s
                    if curr_sub:
                        chunks.append(curr_sub)
                    current_chunk = ""
                else:
                    current_chunk = p
        if current_chunk:
            chunks.append(current_chunk)
        return chunks

    def get_embeddings(self, texts: list[str], api_key: str) -> list[list[float]]:
        """Call GenAI embedding API to convert texts list into high-dimensional vector list."""
        # 客户端必须存进变量：直接链式调用时它会在请求发出前被回收并关闭连接
        client = gemini_client(api_key)
        response = client.models.embed_content(
            model=EMBEDDING_MODEL,
            # One Content per text: gemini-embedding-2 is multimodal and reads a plain list of strings as the
            # parts of ONE content, returning a single combined vector for the whole list
            contents=[google_types.Content(parts=[google_types.Part(text=t)]) for t in texts],
            config={"output_dimensionality": self.dimension}
        )
        if not response or not hasattr(response, 'embeddings'):
            raise RuntimeError("Failed to obtain embeddings from Google GenAI API.")
        embeddings = [emb.values for emb in (response.embeddings or []) if emb.values is not None]
        if len(embeddings) != len(texts):
            # Never pair texts with the wrong vectors; fail the index instead of saving a partial one
            raise RuntimeError(f"Expected {len(texts)} embeddings, got {len(embeddings)}.")
        return embeddings

    def delete_character_lore_index(self, character_id: int) -> None:
        """Remove every chunk stored for this character."""
        table = self._get_or_create_table()
        table.delete(f"character_id = {int(character_id)}")
        logger.info("Deleted LanceDB lore index for character %s", character_id)

    def add_lore_chunks(self, character_id: int, chunks: list[str], vectors: list[list[float]]) -> None:
        """Store chunks with their vectors (one vector per chunk, in the same order)."""
        if len(chunks) != len(vectors):
            raise ValueError(f"Got {len(chunks)} chunks but {len(vectors)} vectors.")
        rows = [
            {"character_id": int(character_id), "text": text, "vector": vector}
            for text, vector in zip(chunks, vectors)
        ]
        if rows:
            self._get_or_create_table().add(rows)

    def query_character_lore(self, character_id, query_text, top_k=3, *, api_key: str) -> list[str]:
        """Convert query_text to vector and find top-k closest matches in DB (using the chatting user's key)."""
        if not query_text or not query_text.strip():
            return []
        try:
            table = self._get_or_create_table()
            if len(table) == 0:
                return []

            query_vector = self.get_embeddings([query_text], api_key)[0]
            results = (
                table.search(query_vector)
                .where(f"character_id = {int(character_id)}")
                .limit(top_k)
                .to_list()
            )
            return [r["text"] for r in results]
        except Exception as e:
            logger.error(f"Error querying LanceDB for character {character_id}: {e}", exc_info=True)
            return []


# 默认实例。建索引的流程（状态、Key、内容变了就放弃）在 web/services/lore_service.py，这里只负责存取向量
_default_service = LoreVectorService()


def chunk_text(text, chunk_size=None):
    return LoreVectorService.chunk_text(text, chunk_size=chunk_size or _default_service.chunk_size)


def get_embeddings(texts: list[str], api_key: str) -> list[list[float]]:
    return _default_service.get_embeddings(texts, api_key)


def add_lore_chunks(character_id, chunks, vectors):
    return _default_service.add_lore_chunks(character_id, chunks, vectors)


def query_character_lore(character_id, query_text, top_k=3, *, api_key):
    return _default_service.query_character_lore(character_id, query_text, top_k, api_key=api_key)


def delete_character_lore_index(character_id):
    return _default_service.delete_character_lore_index(character_id)
