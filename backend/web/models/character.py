from django.utils.timezone import now, localtime
from django.db import models
from web.models.user import UserProfile
import uuid


def photo_upload_path(instance, filename):
    ext = filename.split('.')[-1]
    filename = f'{uuid.uuid4().hex[:10]}.{ext}'
    return f'character/photos/{instance.author.user_id}_{filename}'

def background_image_upload_path(instance, filename):
    ext = filename.split('.')[-1]
    filename = f'{uuid.uuid4().hex[:10]}.{ext}'
    return f'character/background_image/{instance.author.user_id}_{filename}'

class Character(models.Model):
    author = models.ForeignKey(UserProfile, on_delete=models.CASCADE)
    name = models.CharField(max_length=50)
    photo = models.ImageField(upload_to=photo_upload_path)
    background_image = models.ImageField(upload_to=background_image_upload_path)
    create_time = models.DateTimeField(default=now)
    update_time = models.DateTimeField(default=now)
    is_public = models.BooleanField(default=False)
    greeting = models.TextField(max_length=500, blank=True, null=True)
    profile = models.TextField(max_length=100000)
    tags = models.CharField(max_length=500, blank=True, null=True)
    voice_id = models.CharField(max_length=100, blank=True, null=True)
    gender = models.CharField(
        max_length=10,
        default='female',
        choices=[('male', 'Male'), ('female', 'Female'), ('other', 'Other')]
    )
    model_provider = models.CharField(
        max_length=50,
        default='gemini',
        choices=[('gemini', 'Gemini')]
    )
    tts_preset = models.JSONField(default=dict, blank=True)
    chat_count = models.IntegerField(default=0)
    lore_status = models.CharField(max_length=20, default='pending')  # 'pending', 'indexing', 'success', 'failed'
    lore_error = models.TextField(blank=True, default='')

    def __str__(self):
        return f"{self.author.user.username} - {self.name} - {localtime(self.create_time).strftime('%Y-%m-%d %H:%M:%S')}"


def preview_image_upload_path(instance, filename):
    ext = filename.split('.')[-1]
    filename = f'{uuid.uuid4().hex[:10]}.{ext}'
    return f'character/preview_image/{instance.character.author.user_id}_{filename}'


class CharacterDetail(models.Model):
    """
    One-to-One extension of Character that stores large text fields.
    Kept in a separate table so that high-frequency queries on Character
    (list views, homepage) never have to load these heavy columns.
    """
    character = models.OneToOneField(Character, on_delete=models.CASCADE, related_name='detail')
    prompt = models.TextField(max_length=100000, blank=True, default='')
    lore_text = models.TextField(blank=True, default='')
    image_prompt = models.TextField(blank=True, default='')
    preview_image = models.ImageField(upload_to=preview_image_upload_path, blank=True, null=True)

    def __str__(self):
        return f"Detail for {self.character.name}"
