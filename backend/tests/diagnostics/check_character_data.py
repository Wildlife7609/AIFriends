import os
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from web.models.character import Character

def check_db_character_data():
    """
    诊断 SQLite 数据库中已有的 Character 角色数据
    
    1. 检查是否存在 Character 记录。
    2. 打印其 ID、名称、绑定的作者以及图片文件名称。
    """
    print("=== Diagnostic: Check SQLite Character Data ===")
    try:
        character = Character.objects.first()
        if not character:
            print("❌ No character found in database. Please run or create a character first.")
            return
            
        print("✅ Found Character in database:")
        print("   First character id:", character.id)
        print("   Name:", character.name)
        print("   Author:", character.author.user.username)
        print("   Photo name:", character.photo.name)
        print("   Background image name:", character.background_image.name)
    except Exception as e:
        print("❌ Diagnostic failed with error:", e)

if __name__ == "__main__":
    check_db_character_data()
