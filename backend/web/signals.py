import atexit
import logging
from concurrent.futures import ThreadPoolExecutor
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from django.conf import settings
from django.core.files.storage import default_storage
from web.models.friend import Message
from web.models.character import Character, CharacterDetail
from web.models.user import UserProfile
from web.utils.vector_db import delete_character_lore_index

logger = logging.getLogger(__name__)

# Default user profile photo path constant to avoid hardcoding
DEFAULT_USER_PHOTO = "user/photos/default.png"

# Bounded thread pool for handling background cleanups safely without thread explosion
_cleanup_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="signal_cleanup")

# Ensure the executor doesn't wait for pending/queued tasks when the server is shutting down
atexit.register(_cleanup_executor.shutdown, wait=False)

def _async_remove_storage_file(name, file_desc):
    """Background helper to delete a file from storage (local or GCS) asynchronously."""
    if not name:
        return
    try:
        if default_storage.exists(name):
            default_storage.delete(name)
            logger.info(f"Signals (Async): Deleted {file_desc}: {name}")
    except Exception as e:
        logger.error(f"Signals (Async): Failed to delete {file_desc} {name}: {e}", exc_info=True)

def _async_remove_user_photo(photo_name, username):
    """Background helper to delete user profile photos asynchronously."""
    if photo_name and photo_name != DEFAULT_USER_PHOTO:
        _async_remove_storage_file(photo_name, f"user photo for {username}")

@receiver(post_delete, sender=Message)
def cleanup_message_files(sender, instance, **kwargs):
    """当任何 Message 记录被删除时，自动在事务提交后异步删除存储中的语音文件和自画像文件"""
    audio_name = instance.audio_file if instance.audio_file else None

    image_name = None
    if instance.message_type == 'image' and instance.output:
        if 'selfies/' in instance.output:
            image_name = 'selfies/' + instance.output.split('selfies/', 1)[1].split('?')[0].split('#')[0]
        else:
            media_url = settings.MEDIA_URL
            if instance.output.startswith(media_url):
                image_name = instance.output[len(media_url):].split('?')[0]
            else:
                image_name = instance.output
        logger.debug("Message post_delete: instance.output=%r → image_name=%r", instance.output, image_name)

    def do_cleanup():
        if audio_name:
            _cleanup_executor.submit(_async_remove_storage_file, audio_name, "message audio")
        if image_name:
            _cleanup_executor.submit(_async_remove_storage_file, image_name, "message selfie")

    transaction.on_commit(do_cleanup)


@receiver(post_delete, sender=Character)
def cleanup_character_assets(sender, instance, **kwargs):
    """当 Character 角色卡被彻底删除时，在事务提交后自动清理头像、背景图和 LanceDB 向量背景索引"""
    photo_name = instance.photo.name if instance.photo else None
    bg_name = instance.background_image.name if instance.background_image else None
    char_id = instance.id

    def delete_lore(character_id):
        try:
            delete_character_lore_index(character_id)
            logger.info(f"Signals (Async): Cleaned up LanceDB vector lore index for character {character_id}")
        except Exception as e:
            logger.error(f"Signals (Async): Failed to delete character lore index for {character_id}: {e}", exc_info=True)

    def do_cleanup():
        if photo_name:
            _cleanup_executor.submit(_async_remove_storage_file, photo_name, "character photo")
        if bg_name:
            _cleanup_executor.submit(_async_remove_storage_file, bg_name, "character background")
        _cleanup_executor.submit(delete_lore, char_id)

    transaction.on_commit(do_cleanup)


@receiver(post_delete, sender=CharacterDetail)
def cleanup_character_detail_assets(sender, instance, **kwargs):
    """当 CharacterDetail 记录被删除时，在事务提交后自动异步清理其生成的 preview_image"""
    preview_name = instance.preview_image.name if instance.preview_image else None
    if preview_name:
        transaction.on_commit(
            lambda: _cleanup_executor.submit(_async_remove_storage_file, preview_name, "character preview image")
        )


@receiver(post_delete, sender=UserProfile)
def cleanup_user_assets(sender, instance, **kwargs):
    """当 UserProfile 个人资料被删除时，在事务提交后自动异步清理其头像和自定义背景图"""
    photo_name = instance.photo.name if instance.photo else None
    background_name = instance.background_image.name if instance.background_image else None
    username = instance.user.username if instance.user else "unknown"

    def do_cleanup():
        if photo_name:
            _cleanup_executor.submit(_async_remove_user_photo, photo_name, username)
        if background_name:
            _cleanup_executor.submit(_async_remove_storage_file, background_name, f"background for {username}")

    transaction.on_commit(do_cleanup)


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    """当创建新 User 时，自动为其创建对应的 UserProfile 记录"""
    if created:
        UserProfile.objects.get_or_create(user=instance)

