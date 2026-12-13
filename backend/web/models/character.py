import os
import uuid
from django.db import models
from web.models.user import UserProfile


# 背景资料（lore）的长度上限，前后端以这里为准（前端 Lore.vue 里的同名常量要和它保持一致）。
# 每次检索只取 3 段，资料越精炼效果越好；太长还会让索引调用很多次 embedding，烧作者的额度、容易撞上限流。
# 以后不够用可以直接调大；调小会让已有的超长角色改不了背景资料，所以先从小的开始。
LORE_MAX_CHARS = 200_000
LORE_TOO_LONG_MSG = (
    f"Lore is too long (max {LORE_MAX_CHARS:,} characters). "
    "Keep the facts the character needs and remove the rest."
)


def _generate_upload_path(folder: str, user_id, filename: str) -> str:
    _, ext = os.path.splitext(filename)
    ext = ext.lstrip('.').lower() or 'jpg'
    return f'character/{folder}/{user_id}_{uuid.uuid4().hex[:10]}.{ext}'


def photo_upload_path(instance, filename):
    return _generate_upload_path('photos', instance.author_id, filename)


def background_image_upload_path(instance, filename):
    return _generate_upload_path('background_image', instance.author_id, filename)


def preview_image_upload_path(instance, filename):
    return _generate_upload_path('preview_image', instance.character.author_id, filename)


class LoreStatus(models.TextChoices):
    """背景资料索引的状态。没有背景资料的角色一直停在 PENDING（前端不显示状态栏）。"""
    PENDING = 'pending', 'Pending'      # 已投递索引任务，等 worker 执行
    INDEXING = 'indexing', 'Indexing'   # worker 正在建索引
    SUCCESS = 'success', 'Success'
    FAILED = 'failed', 'Failed'


class Character(models.Model):
    author = models.ForeignKey(UserProfile, on_delete=models.CASCADE)
    name = models.CharField(max_length=50)
    photo = models.ImageField(upload_to=photo_upload_path)
    background_image = models.ImageField(upload_to=background_image_upload_path)
    create_time = models.DateTimeField(auto_now_add=True)
    update_time = models.DateTimeField(auto_now=True)
    is_public = models.BooleanField(default=False)
    greeting = models.TextField(max_length=500, blank=True, default='')
    profile = models.TextField(max_length=500, blank=True, default='')
    tags = models.CharField(max_length=500, blank=True, default='')
    voice_id = models.CharField(max_length=100, blank=True, default='')
    gender = models.CharField(
        max_length=10,
        default='female',
        choices=[('female', 'Female'), ('male', 'Male')]
    )
    tts_preset = models.JSONField(default=dict, blank=True)
    chat_count = models.IntegerField(default=0)
    lore_status = models.CharField(max_length=20, choices=LoreStatus.choices, default=LoreStatus.PENDING)
    lore_error = models.TextField(blank=True, default='')
    # 索引状态最后一次有进展的时间（投递、开始、每处理完一批）。worker 被杀时状态会停在 pending/indexing，
    # 长时间没有进展就当作被中断（见 web/services/lore_service.py）
    lore_status_at = models.DateTimeField(null=True, blank=True)

    @property
    def photo_url(self):
        return self.photo.url if self.photo else ''

    @property
    def background_image_url(self):
        return self.background_image.url if self.background_image else ''

    def __str__(self):
        return f"{self.name} (id={self.id})"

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
            'create_time': self.create_time,
            'author': author.to_dict() if author else {}
        }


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
        return f"Detail for Character {self.character_id}"
