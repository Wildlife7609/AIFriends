import uuid
from django.contrib.auth.models import User
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils.timezone import localtime


def photo_upload_path(instance, filename):
    ext = filename.split('.')[-1]
    filename = f'{uuid.uuid4().hex[:10]}.{ext}'
    return f'user/photos/{instance.user_id}_{filename}'


class UserProfile(models.Model):
    # Links to Django's built-in User (already has username, email, password)
    user = models.OneToOneField(User, on_delete=models.CASCADE)

    # Extra profile fields not in User
    photo = models.ImageField(default='user/photos/default.png', upload_to=photo_upload_path)
    profile = models.TextField(default='Welcome to my profile!', max_length=500)
    create_time = models.DateTimeField(auto_now_add=True)
    update_time = models.DateTimeField(auto_now=True)

    @property
    def photo_url(self):
        return self.photo.url if self.photo else ''

    def to_dict(self):
        return {
            'user_id': self.user.id,
            'username': self.user.username,
            'photo': self.photo_url,
            'profile': self.profile,
        }

    def __str__(self):
        return f'{self.user.username} - {localtime(self.create_time).strftime("%Y-%m-%d %H:%M:%S")}'


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    if created:
        UserProfile.objects.get_or_create(user=instance)



