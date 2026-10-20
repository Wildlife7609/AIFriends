import uuid
from django.contrib.auth.models import User
from django.db import models
from django.utils.timezone import localtime


def photo_upload_path(instance, filename):
    ext = filename.split('.')[-1]
    filename = f'{uuid.uuid4().hex[:10]}.{ext}'
    return f'user/photos/{instance.user_id}_{filename}'


class PhotoQuality(models.TextChoices):
    # Which image model 📷 photos and character previews use, see web/utils/image_models.py
    FAST = 'fast', 'Fast'
    HD = 'hd', 'HD'


class UserProfile(models.Model):
    # Links to Django's built-in User (already has username, email, password)
    user = models.OneToOneField(User, on_delete=models.CASCADE)

    # Extra profile fields not in User
    photo = models.ImageField(default='user/photos/default.png', upload_to=photo_upload_path)
    profile = models.TextField(default='Welcome to my profile!', max_length=500)
    # A private setting: deliberately left out of to_dict(), which other users can see
    photo_quality = models.CharField(max_length=8, choices=PhotoQuality.choices, default=PhotoQuality.FAST)
    create_time = models.DateTimeField(auto_now_add=True)
    update_time = models.DateTimeField(auto_now=True)

    @property
    def photo_url(self):
        return self.photo.url if self.photo else ''

    def to_dict(self):
        return {
            'user_id': self.user_id,
            'username': self.user.username,
            'photo': self.photo_url,
            'profile': self.profile,
        }

    def __str__(self):
        return f'{self.user.username} - {localtime(self.create_time).strftime("%Y-%m-%d %H:%M:%S")}'


class UserGeminiKey(models.Model):
    """
    The user's own Gemini API key, used for all of their AI requests.
    Kept out of UserProfile so it can never leak through UserProfile.to_dict().
    Only the encrypted key and its last 4 characters are stored.
    """
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='gemini_key')
    encrypted_key = models.TextField()
    key_hint = models.CharField(max_length=8)
    update_time = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.user.username} - ****{self.key_hint}'
