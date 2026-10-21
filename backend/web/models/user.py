import uuid
from django.contrib.auth.models import User
from django.db import models
from django.utils.timezone import localtime


def photo_upload_path(instance, filename):
    ext = filename.split('.')[-1]
    filename = f'{uuid.uuid4().hex[:10]}.{ext}'
    return f'user/photos/{instance.user_id}_{filename}'


def background_upload_path(instance, filename):
    ext = filename.split('.')[-1]
    filename = f'{uuid.uuid4().hex[:10]}.{ext}'
    return f'user/backgrounds/{instance.user_id}_{filename}'


class UserProfile(models.Model):
    # Links to Django's built-in User (already has username, email, password)
    user = models.OneToOneField(User, on_delete=models.CASCADE)

    # Extra profile fields not in User
    photo = models.ImageField(default='user/photos/default.png', upload_to=photo_upload_path)
    profile = models.TextField(default='Welcome to my profile!', max_length=500)
    # Page background (see web/utils/backgrounds.py). Private to the user, so kept out of to_dict().
    background_preset = models.CharField(max_length=20, default='street')
    background_veil = models.PositiveSmallIntegerField(null=True, blank=True)  # None: the preset's own veil
    background_image = models.ImageField(blank=True, upload_to=background_upload_path)
    create_time = models.DateTimeField(auto_now_add=True)
    update_time = models.DateTimeField(auto_now=True)

    @property
    def photo_url(self):
        return self.photo.url if self.photo else ''

    def background_dict(self):
        return {
            'preset': self.background_preset,
            'veil': self.background_veil,
            'image': self.background_image.url if self.background_image else '',
        }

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
