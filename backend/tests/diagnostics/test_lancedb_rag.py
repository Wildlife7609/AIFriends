import os
import time
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from web.models.character import Character
from web.utils.vector_db import query_character_lore, index_character_lore
from tests.diagnostics.diag_utils import load_test_key, refuse_if_shared_storage

# 用法：USE_GCS=False python -m tests.diagnostics.test_lancedb_rag
#（Key 读取方式见 diag_utils.load_test_key）

def run_lancedb_rag_test():
    """
    诊断 LanceDB 向量检索与 RAG 系统的写入与检索性能
    
    1. 获取一个已有的角色进行背景设定的写入测试。
    2. 保存原先的角色设定 states (lore_text, lore_status, lore_error)。
    3. 将一段特定的介绍信息写入角色的 lore_text，并触发背景索引函数 `index_character_lore`。
    4. 轮询并等待背景索引状态在数据库中变为 'success'。
    5. 成功后，使用 query_character_lore 模块进行 2 组语义相似度查询（关于技能和喜好），确认结果是否能正确召回特定的关键词。
    6. 测试完毕后还原角色的原始数据状态。
    """
    print("=== Testing LanceDB Character Lore RAG System ===")
    # 测试会写入索引但结束后不会删除，不能写进与线上共用的存储
    refuse_if_shared_storage("test_lancedb_rag")
    API_KEY = load_test_key()

    # 1. 获取一个角色
    character = Character.objects.first()
    if not character:
        print("❌ Error: No character found in database. Please create a character first.")
        return
        
    print(f"Testing with Character: ID={character.id}, Name='{character.name}'")
    print(f"Original Lore Status: {character.lore_status}")
    
    from web.models.character import CharacterDetail
    detail, _ = CharacterDetail.objects.get_or_create(character=character)
    
    # 备份
    orig_text = detail.lore_text
    orig_status = character.lore_status
    orig_error = character.lore_error
    
    try:
        # 2. 定义用于检索验证的自定义设定文本
        test_lore = (
            "五条悟是《咒术回战》中的主要角色。他是特级咒术师，被称为当世最强的咒术师。\n"
            "他最强大的技能包括无下限术式、苍、赫、茈以及领域展开“无量空处”。\n"
            "五条悟非常喜欢吃甜食，特别是喜久福。他的眼睛是苍天之瞳（六眼），平时总是戴着眼罩。"
        )
        
        print("\n[Step 1] Triggering background vector indexing...")
        detail.lore_text = test_lore
        detail.save()
        index_character_lore(character.id, test_lore, API_KEY)
        
        # 3. 轮询数据库中的索引状态
        print("[Step 2] Polling background thread status...")
        max_attempts = 15
        success = False
        
        for attempt in range(1, max_attempts + 1):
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
        
        # 4. 进行向量数据库相似度召回测试
        print("\n[Step 3] Querying LanceDB via similarity search...")
        
        # 查询一：关于最强技能
        query_1 = "五条悟的最强技能是什么？"
        print(f"  Query 1: '{query_1}'")
        results_1 = query_character_lore(character.id, query_1, top_k=2, api_key=API_KEY)
        print("  Results:")
        for idx, text in enumerate(results_1, 1):
            print(f"    {idx}. {text}")
        
        # 验证是否召回了核心词
        has_skills = any("无下限术式" in r or "无量空处" in r for r in results_1)
        if has_skills:
            print("  🎉 Match found for skills!")
        else:
            print("  ⚠️ Warning: Expected skill keywords not found in top results.")
            
        # 查询二：关于喜欢的甜食
        query_2 = "五条悟平时喜欢吃什么甜食？"
        print(f"\n  Query 2: '{query_2}'")
        results_2 = query_character_lore(character.id, query_2, top_k=2, api_key=API_KEY)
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
        # 还原状态
        print("\n[Step 4] Restoring original character state in SQLite...")
        detail.lore_text = orig_text
        detail.save()
        character.lore_status = orig_status
        character.lore_error = orig_error
        character.save()
        print("✅ Restored original character database state.")

if __name__ == "__main__":
    run_lancedb_rag_test()
