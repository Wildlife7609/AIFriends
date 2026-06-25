import os
import atexit
import logging
from concurrent.futures import ThreadPoolExecutor
from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.conf import settings
from web.models.friend import Message
from web.models.character import Character
from web.models.user import UserProfile
from web.utils.vector_db import delete_character_lore_index

logger = logging.getLogger(__name__)

# Default user profile photo path constant to avoid hardcoding
DEFAULT_USER_PHOTO = "user/photos/default.png"

# Bounded thread pool for handling background cleanups safely without thread explosion
_cleanup_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="signal_cleanup")

# Ensure the executor doesn't wait for pending/queued tasks when the server is shutting down
atexit.register(_cleanup_executor.shutdown, wait=False)

def _async_remove_file(file_path, file_desc):
    """Background helper to delete files asynchronously."""
    if file_path and os.path.exists(file_path):
        try:
            os.remove(file_path)
            logger.info(f"Signals (Async): Deleted {file_desc}: {file_path}")
        except Exception as e:
            logger.error(f"Signals (Async): Failed to delete {file_desc} {file_path}: {e}", exc_info=True)

def _async_remove_user_photo(photo_name, username):
    """Background helper to delete user profile photos asynchronously."""
    if photo_name and photo_name != DEFAULT_USER_PHOTO:
        photo_path = os.path.join(settings.MEDIA_ROOT, photo_name)
        if os.path.exists(photo_path):
            try:
                os.remove(photo_path)
                logger.info(f"Signals (Async): Cleaned up photo for user profile {username}")
            except Exception as e:
                logger.error(f"Signals (Async): Failed to delete user profile photo for {username}: {e}", exc_info=True)

@receiver(post_delete, sender=Message)
def cleanup_message_files(sender, instance, **kwargs):
    """当任何 Message 记录被删除时，自动在事务提交后异步删除磁盘上的语音文件和自画像物理文件"""
    audio_path = None
    if instance.audio_file:
        audio_path = os.path.join(settings.MEDIA_ROOT, instance.audio_file)
        
    image_path = None
    if instance.message_type == 'image' and instance.output:
        if instance.output.startswith('/media/'):
            rel_path = instance.output.replace('/media/', '', 1)
            image_path = os.path.join(settings.MEDIA_ROOT, rel_path)

    def do_cleanup():
        if audio_path:
            _cleanup_executor.submit(_async_remove_file, audio_path, "message audio")
        if image_path:
            _cleanup_executor.submit(_async_remove_file, image_path, "message selfie")

    transaction.on_commit(do_cleanup)

@receiver(post_delete, sender=Character)
def cleanup_character_assets(sender, instance, **kwargs):
    """当 Character 角色卡被彻底删除时，在事务提交后自动清理头像、背景图和 LanceDB 向量背景索引"""
    photo_path = None
    if instance.photo and instance.photo.name:
        photo_path = os.path.join(settings.MEDIA_ROOT, instance.photo.name)
        
    bg_path = None
    if instance.background_image and instance.background_image.name:
        bg_path = os.path.join(settings.MEDIA_ROOT, instance.background_image.name)
        
    char_id = instance.id

    def delete_lore(character_id):
        try:
            delete_character_lore_index(character_id)
            logger.info(f"Signals (Async): Cleaned up LanceDB vector lore index for character {character_id}")
        except Exception as e:
            logger.error(f"Signals (Async): Failed to delete character lore index for {character_id}: {e}", exc_info=True)

    def do_cleanup():
        if photo_path:
            _cleanup_executor.submit(_async_remove_file, photo_path, "character photo")
        if bg_path:
            _cleanup_executor.submit(_async_remove_file, bg_path, "character background")
        _cleanup_executor.submit(delete_lore, char_id)

    transaction.on_commit(do_cleanup)

@receiver(post_delete, sender=UserProfile)
def cleanup_user_assets(sender, instance, **kwargs):
    """当 UserProfile 个人资料被删除时，在事务提交后自动异步清理其头像"""
    photo_name = None
    if instance.photo and hasattr(instance.photo, 'name'):
        photo_name = instance.photo.name
        
    username = instance.user.username if instance.user else "unknown"

    def do_cleanup():
        if photo_name:
            _cleanup_executor.submit(_async_remove_user_photo, photo_name, username)

    transaction.on_commit(do_cleanup)
