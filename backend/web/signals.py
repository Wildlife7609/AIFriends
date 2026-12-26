import logging
from django.contrib.auth.models import User
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from web.models.friend import Message
from web.models.character import Character, CharacterDetail
from web.models.user import UserProfile
from web.tasks import delete_lore_index, delete_storage_files

logger = logging.getLogger(__name__)

# Default user profile photo path constant to avoid hardcoding
DEFAULT_USER_PHOTO = "user/photos/default.png"

# 记录删除后，存储里的文件和向量索引交给后台任务删除（见 web/tasks.py）。
# 任务和删除记录在同一个事务里投递：删除失败回滚时任务也撤销，文件不会被误删；提交后 worker 才会执行。


def _delete_files_later(*names):
    names = [name for name in names if name]
    if names:
        delete_storage_files.enqueue(names)


@receiver(post_delete, sender=Message)
def cleanup_message_files(sender, instance, **kwargs):
    """Message 删除后，删掉它的语音文件和照片文件"""
    _delete_files_later(instance.audio_file or None, instance.image_file or None)


@receiver(post_save, sender=Character)
def create_character_detail(sender, instance, created, raw=False, **kwargs):
    """当创建新 Character 时，自动为其创建对应的 CharacterDetail 记录，保证 1:1 强一致。"""
    if created and not raw:
        CharacterDetail.objects.get_or_create(character=instance)


@receiver(post_delete, sender=Character)
def cleanup_character_assets(sender, instance, **kwargs):
    """Character 删除后，删掉头像、背景图和向量索引"""
    _delete_files_later(
        instance.photo.name if instance.photo else None,
        instance.background_image.name if instance.background_image else None,
    )
    delete_lore_index.enqueue(instance.id)


@receiver(post_delete, sender=CharacterDetail)
def cleanup_character_detail_assets(sender, instance, **kwargs):
    """CharacterDetail 删除后，删掉生成的预览图"""
    _delete_files_later(instance.preview_image.name if instance.preview_image else None)


@receiver(post_delete, sender=UserProfile)
def cleanup_user_assets(sender, instance, **kwargs):
    """UserProfile 删除后，删掉头像（默认头像除外）和自定义背景图"""
    photo_name = instance.photo.name if instance.photo else None
    if photo_name == DEFAULT_USER_PHOTO:
        photo_name = None
    _delete_files_later(photo_name, instance.background_image.name if instance.background_image else None)


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    """当创建新 User 时，自动为其创建对应的 UserProfile 记录"""
    if created:
        UserProfile.objects.get_or_create(user=instance)

