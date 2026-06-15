import os
import django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from web.models.character import Character
try:
    c = Character.objects.first()
    print("First character id:", c.id)
    print("Author:", c.author.user.username)
    print("Photo name:", c.photo.name)
    print("Background image name:", c.background_image.name)
except Exception as e:
    print("Error:", e)
