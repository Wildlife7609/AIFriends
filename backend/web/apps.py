from django.apps import AppConfig


class WebConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'web'

    def ready(self):
        import web.signals
        self.ensure_default_avatar()

    def ensure_default_avatar(self):
        import os
        import shutil
        import logging
        from django.conf import settings
        
        logger = logging.getLogger(__name__)
        photo_dir = os.path.join(settings.MEDIA_ROOT, 'user/photos')
        photo_path = os.path.join(photo_dir, 'default.png')
        
        if not os.path.exists(photo_path):
            try:
                os.makedirs(photo_dir, exist_ok=True)
                src = os.path.join(settings.BASE_DIR, 'web/defaults/default.png')
                if os.path.exists(src):
                    shutil.copy2(src, photo_path)
                    logger.info(f"Successfully copied default avatar from {src} to {photo_path}")
                else:
                    logger.warning(f"Default avatar source not found at {src}")
            except Exception as e:
                logger.error(f"Failed to copy default avatar: {e}", exc_info=True)

