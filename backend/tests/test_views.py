import os
import django

# Initialize Django first
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

# Now import Django models and view components
from django.test import RequestFactory
from django.contrib.auth.models import User
from rest_framework.test import force_authenticate
from web.models.character import Character
from web.models.friend import Friend
from web.views.create.character.get_single import CharacterGetSingleView
from web.views.create.character.update import CharacterUpdateView

def test_character_views():
    print("=== Testing Character Views ===")
    
    # 1. Fetch a user and character
    character = Character.objects.first()
    if not character:
        print("❌ Error: Create a character first to run this view test.")
        return
        
    user = character.author.user
    print(f"Testing with User: '{user.username}', Character ID: {character.id} ('{character.name}')")
    
    factory = RequestFactory()
    
    # 2. Test CharacterGetSingleView
    print("\n[Test 1] Testing CharacterGetSingleView...")
    request = factory.get(f"/api/create/character/get_single/?character_id={character.id}")
    view = CharacterGetSingleView.as_view()
    
    # Authenticate and dispatch
    force_authenticate(request, user=user)
    response = view(request)
    
    assert response.status_code == 200, f"Expected 200, got {response.status_code}"
    data = response.data
    assert data['result'] is True, f"Expected result=True, got {data}"
    print("✅ GetSingleView returns successfully!")
    print(f"   Lore Text: {data['data'].get('lore_text')}")
    print(f"   Lore Status: {data['data'].get('lore_status')}")
    
    # Test only_status optimization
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

    # 3. Test CharacterUpdateView
    print("\n[Test 2] Testing CharacterUpdateView...")
    # Send some updated lore text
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
    
    # Backup original states
    orig_lore = character.lore_text
    orig_status = character.lore_status
    orig_error = character.lore_error
    
    try:
        response = view(request)
        assert response.status_code == 200, f"Expected 200, got {response.status_code}"
        update_data = response.data
        assert update_data['result'] is True, f"Expected result=True, got {update_data}"
        print("✅ UpdateView returns successfully!")
        
        # Verify db field changes
        character.refresh_from_db()
        print(f"   Updated status in DB: {character.lore_status}")
        assert character.lore_text == new_lore_text, "Lore text was not updated in database"
        
    finally:
        # Restore character state
        character.lore_text = orig_lore
        character.lore_status = orig_status
        character.lore_error = orig_error
        character.save()
        print("✅ Restored original character database state.")
        
    print("\n⭐️⭐️⭐️ ALL BACKEND VIEW TESTS PASSED SUCCESSFULLY! ⭐️⭐️⭐️")

if __name__ == "__main__":
    test_character_views()
