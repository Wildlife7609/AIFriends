import os
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from django.test import RequestFactory
from rest_framework.test import force_authenticate
from web.models.character import Character
from web.views.create.character.get_single import CharacterGetSingleView
from web.views.create.character.update import CharacterUpdateView

def test_character_views():
    """
    测试角色管理视图接口 (Character Views)
    
    1. 测试 CharacterGetSingleView：
       - 验证获取单个角色详情是否返回成功 (status_code == 200)。
       - 验证 only_status 优化参数是否能只获取 lore_status，而不加载 lore_text 详情。
    2. 测试 CharacterUpdateView：
       - 验证更新角色的背景 lore 设定。
       - 验证数据库中对应的字段值被正确修改。
       - 验证更新后重新加载和状态重置。
    """
    print("=== Testing Character Views ===")
    
    # 1. 获取一个已有的角色进行测试
    character = Character.objects.first()
    if not character:
        print("❌ Error: Create a character first to run this view test.")
        return
        
    user = character.author.user
    print(f"Testing with User: '{user.username}', Character ID: {character.id} ('{character.name}')")
    
    factory = RequestFactory()
    
    # 2. 测试 CharacterGetSingleView
    print("\n[Test 1] Testing CharacterGetSingleView...")
    request = factory.get(f"/api/create/character/get_single/?character_id={character.id}")
    view = CharacterGetSingleView.as_view()
    
    # 进行身份认证并调度请求
    force_authenticate(request, user=user)
    response = view(request)
    
    assert response.status_code == 200, f"Expected 200, got {response.status_code}"
    data = response.data
    assert data['result'] is True, f"Expected result=True, got {data}"
    print("✅ GetSingleView returns successfully!")
    print(f"   Lore Text: {data['data'].get('lore_text')}")
    print(f"   Lore Status: {data['data'].get('lore_status')}")
    
    # 测试 only_status 优化参数
    print("\n[Test 1b] Testing CharacterGetSingleView with only_status=true...")
    request_only_status = factory.get(f"/api/create/character/get_single/?character_id={character.id}&only_status=true")
    force_authenticate(request_only_status, user=user)
    response_only_status = view(request_only_status)
    assert response_only_status.status_code == 200
    data_only_status = response_only_status.data
    assert data_only_status['result'] is True
    assert 'lore_status' in data_only_status['data']
    assert 'lore_text' not in data_only_status['data']
    print("✅ GetSingleView only_status optimization works!")

    # 3. 测试 CharacterUpdateView
    print("\n[Test 2] Testing CharacterUpdateView...")
    # 发送包含新 lore 文本的更新请求
    new_lore_text = "这是测试设定的新描述。"
    request = factory.post(
        "/api/create/character/update/",
        data={
            "character_id": character.id,
            "lore_text": new_lore_text
        }
    )
    view = CharacterUpdateView.as_view()
    force_authenticate(request, user=user)
    
    # 备份数据库原始状态，以便测试后还原
    from web.models.character import CharacterDetail
    detail, _ = CharacterDetail.objects.get_or_create(character=character)
    orig_lore = detail.lore_text
    orig_status = character.lore_status
    orig_error = character.lore_error
    
    try:
        response = view(request)
        assert response.status_code == 200, f"Expected 200, got {response.status_code}"
        update_data = response.data
        assert update_data['result'] is True, f"Expected result=True, got {update_data}"
        print("✅ UpdateView returns successfully!")
        
        # 验证数据库字段是否发生改变
        character.refresh_from_db()
        detail.refresh_from_db()
        print(f"   Updated status in DB: {character.lore_status}")
        assert detail.lore_text == new_lore_text, "Lore text was not updated in database"
        
    finally:
        # 恢复角色的数据库原始状态
        detail.lore_text = orig_lore
        detail.save()
        character.lore_status = orig_status
        character.lore_error = orig_error
        character.save()
        print("✅ Restored original character database state.")
        
    print("\n⭐️⭐️⭐️ ALL BACKEND VIEW TESTS PASSED SUCCESSFULLY! ⭐️⭐️⭐️")

if __name__ == "__main__":
    test_character_views()
