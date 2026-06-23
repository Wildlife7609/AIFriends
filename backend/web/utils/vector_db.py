import os
import threading
import uuid
import re
import traceback
import lancedb
import pyarrow as pa
from django.conf import settings
from google import genai

def get_or_create_table(db, table_name="character_lore"):
    """
    Open or create the LanceDB character_lore table with a strict PyArrow schema.
    We define vector dimension as 768, which is the output of 'text-embedding-004'.
    """
    if table_name in db.table_names():
        return db.open_table(table_name)
    else:
        schema = pa.schema([
            pa.field("character_id", pa.int64()),
            pa.field("text", pa.string()),
            pa.field("vector", pa.list_(pa.float32(), 768))
        ])
        return db.create_table(table_name, schema=schema)

def chunk_text(text, chunk_size=400):
    """
    Split the input text into semantic paragraphs/sentences of size <= chunk_size.
    Prevents breaking mid-sentence.
    """
    if not text or not text.strip():
        return []
    
    paragraphs = text.split('\n')
    chunks = []
    current_chunk = ""
    
    for p in paragraphs:
        p = p.strip()
        if not p:
            continue
        # If the paragraph fits in the current chunk, append it
        if len(current_chunk) + len(p) <= chunk_size:
            if current_chunk:
                current_chunk += "\n" + p
            else:
                current_chunk = p
        else:
            # Save the current chunk if it exists
            if current_chunk:
                chunks.append(current_chunk)
            
            # If the paragraph itself exceeds chunk_size, split it by sentence endings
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

def bg_index_character_lore(character_id, raw_text):
    """
    Background worker thread function to chunk, embed, and store character lore in LanceDB.
    Updates character.lore_status to success or failed.
    """
    from django.db import close_old_connections
    from web.models.character import Character
    
    # Close Django database connections to prevent connection staleness in threads
    close_old_connections()
    
    try:
        # Fetch current state from DB
        character = Character.objects.get(id=character_id)
        
        # If the lore text has changed since this thread was spawned, abort
        if character.lore_text != raw_text:
            print(f"Character {character_id} lore text was modified/cleared in DB before indexing started. Aborting.")
            return

        # 1. Update status to indexing
        character.lore_status = 'indexing'
        character.lore_error = ''
        character.save()
        
        # 2. Connect to LanceDB and get/create table
        db_path = os.path.join(settings.BASE_DIR, 'lancedb')
        os.makedirs(db_path, exist_ok=True)
        db = lancedb.connect(db_path)
        table = get_or_create_table(db)
        
        # 3. Clean existing index entries for this character
        table.delete(f"character_id = {character_id}")
        
        # If text is empty, set status to success and finish
        if not raw_text.strip():
            character.refresh_from_db()
            if character.lore_text == raw_text:
                character.lore_status = 'success'
                character.save()
            return
            
        # 4. Segment text into chunks
        chunks = chunk_text(raw_text)
        if not chunks:
            character.refresh_from_db()
            if character.lore_text == raw_text:
                character.lore_status = 'success'
                character.save()
            return
            
        # 5. Fetch embeddings from Google GenAI API in batches to stay within rate limits
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not configured in environment variables.")
            
        client = genai.Client(api_key=api_key)
        
        batch_size = 15
        data_to_insert = []
        
        for i in range(0, len(chunks), batch_size):
            # Check if character still exists and has not changed before calling Google GenAI embedding API
            try:
                db_char = Character.objects.get(id=character_id)
            except Character.DoesNotExist:
                print(f"Character {character_id} was deleted during indexing. Aborting background thread.")
                return

            if db_char.lore_text != raw_text:
                print(f"Character {character_id} lore text was modified/cleared in DB during indexing. Aborting background thread.")
                return

            batch_chunks = chunks[i:i+batch_size]
            
            response = client.models.embed_content(
                model="gemini-embedding-2",
                contents=batch_chunks,
                config=dict(output_dimensionality=768)
            )
            
            if not response or not hasattr(response, 'embeddings'):
                raise RuntimeError("Failed to obtain embeddings from Google GenAI API.")
                
            # Safely handle possible None embeddings
            embeddings = response.embeddings or []
            for idx, emb in enumerate(embeddings):
                data_to_insert.append({
                    "character_id": character_id,
                    "text": batch_chunks[idx],
                    "vector": emb.values
                })
                
        # 6. Check if character still exists and has not changed before committing to LanceDB
        try:
            db_char = Character.objects.get(id=character_id)
        except Character.DoesNotExist:
            print(f"Character {character_id} was deleted during indexing. Aborting.")
            return

        if db_char.lore_text != raw_text:
            print(f"Character {character_id} lore text was modified/cleared in DB before final commit. Aborting.")
            return
            
        table.add(data_to_insert)
        
        db_char.lore_status = 'success'
        db_char.lore_error = ''
        db_char.save()
        
    except Exception as e:
        # Log stack trace for backend debugging
        error_details = traceback.format_exc()
        print(f"Error in bg_index_character_lore for character {character_id}:\n{error_details}")
        try:
            # Recheck if character exists and has not been modified before marking it failed
            # If the text has changed, another thread is indexing, so we shouldn't overwrite status with 'failed'
            character = Character.objects.get(id=character_id)
            if character.lore_text == raw_text:
                character.lore_status = 'failed'
                character.lore_error = f"{type(e).__name__}: {str(e)}"
                character.save()
        except Exception as db_err:
            print(f"Failed to update Character error status: {db_err}")
    finally:
        close_old_connections()

def index_character_lore(character_id, raw_text):
    """
    Entry point to trigger background indexing for a character.
    Changes status to pending and spawns a daemon background thread.
    """
    from web.models.character import Character
    try:
        character = Character.objects.get(id=character_id)
        character.lore_status = 'pending'
        character.lore_error = ''
        character.save()
        
        # Start background daemon thread
        t = threading.Thread(target=bg_index_character_lore, args=(character_id, raw_text), daemon=True)
        t.start()
    except Exception as e:
        print(f"Failed to trigger index_character_lore: {e}")

def query_character_lore(character_id, query_text, top_k=3):
    """
    Embed the query and query LanceDB for the top-k most similar text chunks for a character.
    Returns a list of strings representing the character's background stories.
    """
    if not query_text or not query_text.strip():
        return []
        
    try:
        db_path = os.path.join(settings.BASE_DIR, 'lancedb')
        if not os.path.exists(db_path):
            return []
            
        db = lancedb.connect(db_path)
        if "character_lore" not in db.table_names():
            return []
            
        table = db.open_table("character_lore")
        
        # Fast exit if table is completely empty
        if len(table) == 0:
            return []
            
        # Get query embedding vector
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            print("GEMINI_API_KEY is not configured. Cannot perform RAG query.")
            return []
            
        client = genai.Client(api_key=api_key)
        response = client.models.embed_content(
            model="gemini-embedding-2",
            contents=query_text,
            config=dict(output_dimensionality=768)
        )
        
        embeddings = getattr(response, "embeddings", None) or []
        if not embeddings:
            return []
            
        query_vector = embeddings[0].values
        
        # Query vector database filtered by character_id
        results = (
            table.search(query_vector)
            .where(f"character_id = {character_id}")
            .limit(top_k)
            .to_list()
        )
        
        return [r["text"] for r in results]
        
    except Exception as e:
        print(f"Error querying LanceDB for character {character_id}: {e}")
        return []

def delete_character_lore_index(character_id):
    """
    Remove all vector index entries for a deleted character from LanceDB.
    """
    try:
        db_path = os.path.join(settings.BASE_DIR, 'lancedb')
        if os.path.exists(db_path):
            db = lancedb.connect(db_path)
            if "character_lore" in db.table_names():
                table = db.open_table("character_lore")
                table.delete(f"character_id = {character_id}")
                print(f"Cleaned up LanceDB lore index for character {character_id}")
    except Exception as e:
        print(f"Failed to delete character lore index for {character_id}: {e}")

