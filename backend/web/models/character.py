from django.utils.timezone import localtime
from django.db import models
from web.models.user import UserProfile
import uuid


def _generate_upload_path(folder: str, user_id, filename: str) -> str:
    ext = filename.split('.')[-1]
    return f'character/{folder}/{user_id}_{uuid.uuid4().hex[:10]}.{ext}'

def photo_upload_path(instance, filename):
    return _generate_upload_path('photos', instance.author.user_id, filename)

def background_image_upload_path(instance, filename):
    return _generate_upload_path('background_image', instance.author.user_id, filename)

class Character(models.Model):
    author = models.ForeignKey(UserProfile, on_delete=models.CASCADE)
    name = models.CharField(max_length=50)
    photo = models.ImageField(upload_to=photo_upload_path)
    background_image = models.ImageField(upload_to=background_image_upload_path)
    create_time = models.DateTimeField(auto_now_add=True)
    update_time = models.DateTimeField(auto_now=True)
    is_public = models.BooleanField(default=False)
    greeting = models.TextField(max_length=500, blank=True, null=True)
    profile = models.TextField(max_length=500, blank=True, default='')
    tags = models.CharField(max_length=500, blank=True, null=True)
    voice_id = models.CharField(max_length=100, blank=True, null=True)
    gender = models.CharField(
        max_length=10,
        default='female',
        choices=[('female', 'Female'), ('male', 'Male')]
    )
    tts_preset = models.JSONField(default=dict, blank=True)
    chat_count = models.IntegerField(default=0)
    lore_status = models.CharField(max_length=20, default='pending')  # 'pending', 'indexing', 'success', 'failed'
    lore_error = models.TextField(blank=True, default='')

    @property
    def photo_url(self):
        return self.photo.url if self.photo else ''

    @property
    def background_image_url(self):
        return self.background_image.url if self.background_image else ''

    def __str__(self):
        return f"{self.author.user.username} - {self.name} - {localtime(self.create_time).strftime('%Y-%m-%d %H:%M:%S')}"

    def to_card_dict(self):
        author = self.author
        return {
            'id': self.id,
            'name': self.name,
            'photo': self.photo_url,
            'background_image': self.background_image_url,
            'profile': self.profile,
            'greeting': self.greeting,
            'tags': self.tags,
            'chat_count': self.chat_count,
            'is_public': self.is_public,
            'voice_id': self.voice_id,
            'gender': self.gender,
            'create_time': self.create_time,
            'author': {
                'id': author.user.id,
                'username': author.user.username,
                'photo': author.photo_url,
            } if author else {}
        }


def preview_image_upload_path(instance, filename):
    return _generate_upload_path('preview_image', instance.character.author.user_id, filename)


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

    @property
    def preview_image_url(self):
        return self.preview_image.url if self.preview_image else ''

    def __str__(self):
        return f"Detail for {self.character.name}"
