import os
import threading
import re
import traceback
import lancedb
import pyarrow as pa
from django.conf import settings
import logging
from google.genai import types as google_types
from web.utils.gemini_key import classify_gemini_error, gemini_client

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

    @property
    def db(self):
        """Lazy loader for LanceDB database connection."""
        if self._db is None:
            if not self.db_path.startswith("gs://"):
                os.makedirs(self.db_path, exist_ok=True)
            self._db = lancedb.connect(self.db_path)
        return self._db

    def _get_or_create_table(self):
        """Retrieve table reference, or create it using pyarrow schema if not exists."""
        if self.table_name in self.db.table_names():
            return self.db.open_table(self.table_name)
        
        schema = pa.schema([
            pa.field("character_id", pa.int64()),
            pa.field("text", pa.string()),
            pa.field("vector", pa.list_(pa.float32(), self.dimension))
        ])
        return self.db.create_table(self.table_name, schema=schema)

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
            model="gemini-embedding-2",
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

    def delete_character_lore_index(self, character_id):
        """Remove all database rows matching the character_id."""
        try:
            table = self._get_or_create_table()
            table.delete(f"character_id = {character_id}")
            logger.info(f"Cleaned up LanceDB lore index for character {character_id}")
        except Exception as e:
            logger.error(f"Failed to delete character lore index for {character_id}: {e}", exc_info=True)

    def query_character_lore(self, character_id, query_text, top_k=3, *, api_key: str) -> list[str]:
        """Convert query_text to vector and find top-k closest matches in DB (using the chatting user's key)."""
        if not query_text or not query_text.strip():
            return []
        try:
            table = self._get_or_create_table()
            if len(table) == 0:
                return []
            
            # Generate query vector
            query_vector = self.get_embeddings([query_text], api_key)[0]
            
            # Perform vector similarity search
            results = (
                table.search(query_vector)
                .where(f"character_id = {character_id}")
                .limit(top_k)
                .to_list()
            )
            return [r["text"] for r in results]
        except Exception as e:
            logger.error(f"Error querying LanceDB for character {character_id}: {e}", exc_info=True)
            return []

    def _bg_index_character_lore(self, character_id, raw_text, api_key):
        """Background thread execution code for chunking and index saving (using the author's key)."""
        from django.db import close_old_connections
        from web.models.character import Character, CharacterDetail
        
        close_old_connections()
        try:
            character = Character.objects.get(id=character_id)
            detail, _ = CharacterDetail.objects.get_or_create(character=character)

            if detail.lore_text != raw_text:
                logger.warning(f"Character {character_id} lore text was modified/cleared in DB before indexing started. Aborting.")
                return

            character.lore_status = 'indexing'
            character.lore_error = ''
            character.save(update_fields=['lore_status', 'lore_error'])
            
            table = self._get_or_create_table()
            table.delete(f"character_id = {character_id}")
            
            chunks = self.chunk_text(raw_text, chunk_size=self.chunk_size)
            if not chunks:
                detail.refresh_from_db()
                if detail.lore_text == raw_text:
                    character.lore_status = 'success'
                    character.lore_error = ''
                    character.save(update_fields=['lore_status', 'lore_error'])
                return
                
            batch_size = 15
            data_to_insert = []
            
            for i in range(0, len(chunks), batch_size):
                current_lore = CharacterDetail.objects.filter(character_id=character_id).values_list('lore_text', flat=True).first()
                if current_lore is None:
                    logger.warning(f"Character {character_id} was deleted during indexing. Aborting background thread.")
                    return

                if current_lore != raw_text:
                    logger.warning(f"Character {character_id} lore text was modified/cleared in DB during indexing. Aborting background thread.")
                    return

                batch_chunks = chunks[i:i+batch_size]
                embeddings = self.get_embeddings(batch_chunks, api_key)
                
                for idx, emb_values in enumerate(embeddings):
                    data_to_insert.append({
                        "character_id": character_id,
                        "text": batch_chunks[idx],
                        "vector": emb_values
                    })
                    
            current_lore = CharacterDetail.objects.filter(character_id=character_id).values_list('lore_text', flat=True).first()
            if current_lore is None or current_lore != raw_text:
                logger.warning(f"Character {character_id} lore text was modified or character deleted before commit. Aborting.")
                return
                
            table.add(data_to_insert)
            
            character.lore_status = 'success'
            character.lore_error = ''
            character.save(update_fields=['lore_status', 'lore_error'])
            
        except Exception as e:
            error_details = traceback.format_exc()
            logger.error(f"Error in bg_index_character_lore for character {character_id}:\n{error_details}")
            try:
                character = Character.objects.get(id=character_id)
                current_lore = CharacterDetail.objects.filter(character_id=character_id).values_list('lore_text', flat=True).first()
                if current_lore == raw_text:
                    character.lore_status = 'failed'
                    key_error = classify_gemini_error(e)
                    character.lore_error = key_error.msg if key_error else f"{type(e).__name__}: {str(e)}"
                    character.save(update_fields=['lore_status', 'lore_error'])
            except Exception as db_err:
                logger.error(f"Failed to update Character error status: {db_err}", exc_info=True)
        finally:
            close_old_connections()

    def index_character_lore(self, character_id, raw_text, api_key):
        from web.models.character import Character
        try:
            character = Character.objects.get(id=character_id)
            character.lore_status = 'pending'
            character.lore_error = ''
            character.save(update_fields=['lore_status', 'lore_error'])
            
            t = threading.Thread(
                target=self._bg_index_character_lore, 
                args=(character_id, raw_text, api_key),
                daemon=True
            )
            t.start()
        except Exception as e:
            logger.error(f"Failed to trigger index_character_lore: {e}", exc_info=True)

# Instantiate default singleton service for backward compatibility
_default_service = LoreVectorService()

def chunk_text(text, chunk_size=400):
    return LoreVectorService.chunk_text(text, chunk_size=chunk_size)

def index_character_lore(character_id, raw_text, api_key):
    return _default_service.index_character_lore(character_id, raw_text, api_key)

def query_character_lore(character_id, query_text, top_k=3, *, api_key):
    return _default_service.query_character_lore(character_id, query_text, top_k, api_key=api_key)


def index_character_lore_for_author(character_id, raw_text, author):
    """Index lore with the author's own Gemini key, or mark it failed if they haven't set one."""
    from web.models.character import Character
    from web.utils.gemini_key import GeminiKeyError, get_user_gemini_key
    if not raw_text.strip():
        # Cleared lore only deletes the old index: nothing to embed, so no key is needed
        index_character_lore(character_id, raw_text, None)
        return
    try:
        api_key = get_user_gemini_key(author)
    except GeminiKeyError as e:
        Character.objects.filter(id=character_id).update(lore_status='failed', lore_error=e.msg)
        return
    index_character_lore(character_id, raw_text, api_key)

def delete_character_lore_index(character_id):
    return _default_service.delete_character_lore_index(character_id)
