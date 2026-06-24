import os
import time
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from web.models.character import Character
from web.utils.vector_db import query_character_lore, index_character_lore

def run_test():
    print("=== Testing LanceDB Character Lore RAG System ===")
    
    # 1. Fetch first character to test with
    character = Character.objects.first()
    if not character:
        print("❌ Error: No character found in database. Please create a character first.")
        return
        
    print(f"Testing with Character: ID={character.id}, Name='{character.name}'")
    print(f"Original Lore Status: {character.lore_status}")
    
    # Backup original lore data
    orig_text = character.lore_text
    orig_status = character.lore_status
    orig_error = character.lore_error
    
    try:
        # 2. Define custom test setting content
        test_lore = (
            "五条悟是《咒术回战》中的主要角色。他是特级咒术师，被称为当世最强的咒术师。\n"
            "他最强大的技能包括无下限术式、苍、赫、茈以及领域展开“无量空处”。\n"
            "五条悟非常喜欢吃甜食，特别是喜久福。他的眼睛是苍天之瞳（六眼），平时总是戴着眼罩。"
        )
        
        print("\n[Step 1] Triggering background vector indexing...")
        character.lore_text = test_lore
        character.save()
        index_character_lore(character.id, test_lore)
        
        # 3. Poll indexing status in database
        print("[Step 2] Polling background thread status...")
        max_attempts = 15
        success = False
        
        for attempt in range(1, max_attempts + 1):
            # Refresh character from database
            character.refresh_from_db()
            print(f"  Attempt {attempt}/{max_attempts}: status={character.lore_status}")
            
            if character.lore_status == 'success':
                success = True
                break
            elif character.lore_status == 'failed':
                print(f"❌ Indexing Failed! Error: {character.lore_error}")
                break
                
            time.sleep(1)
            
        if not success:
            print("❌ Error: Indexing did not complete within timeout.")
            return
            
        print("✅ Indexing succeeded!")
        
        # 4. Perform vector similarity queries
        print("\n[Step 3] Querying LanceDB via similarity search...")
        
        # Query 1: Skill lookup
        query_1 = "五条悟的最强技能是什么？"
        print(f"  Query 1: '{query_1}'")
        results_1 = query_character_lore(character.id, query_1, top_k=2)
        print("  Results:")
        for idx, text in enumerate(results_1, 1):
            print(f"    {idx}. {text}")
        
        # Verify if correct chunk is retrieved (should mention "无下限术式" or "苍、赫、茈")
        has_skills = any("无下限术式" in r or "无量空处" in r for r in results_1)
        if has_skills:
            print("  🎉 Match found for skills!")
        else:
            print("  ⚠️ Warning: Expected skill keywords not found in top results.")
            
        # Query 2: Hobby/Sweet food lookup
        query_2 = "五条悟平时喜欢吃什么甜食？"
        print(f"\n  Query 2: '{query_2}'")
        results_2 = query_character_lore(character.id, query_2, top_k=2)
        print("  Results:")
        for idx, text in enumerate(results_2, 1):
            print(f"    {idx}. {text}")
            
        has_sweets = any("甜食" in r or "喜久福" in r for r in results_2)
        if has_sweets:
            print("  🎉 Match found for sweet food!")
        else:
            print("  ⚠️ Warning: Expected food keywords not found in top results.")
            
        if has_skills and has_sweets:
            print("\n⭐️⭐️⭐️ ALL RAG MATCH TESTS PASSED SUCCESSFULLY! ⭐️⭐️⭐️")
        else:
            print("\n❌ Verification failed or was partially incomplete.")
            
    finally:
        # Restore original character lore database states
        print("\n[Step 4] Restoring original character state in SQLite...")
        character.lore_text = orig_text
        character.lore_status = orig_status
        character.lore_error = orig_error
        character.save()
        print("✅ Restored original character database state.")

if __name__ == "__main__":
    run_test()
