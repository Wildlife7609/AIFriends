import logging
from django.core.cache import cache
from django.core.files.storage import default_storage
from storages.backends.gcloud import GoogleCloudStorage
from storages.utils import clean_name

logger = logging.getLogger(__name__)


class CachedGoogleCloudStorage(GoogleCloudStorage):
    """
    带本地内存缓存的 GoogleCloudStorage 存储后端。
    将私有签名 URL 缓存在本地内存中，避免重复远程调用 Google IAM 签名 API。
    """

    def _get_cache_key(self, name: str) -> str:
        """统一生成标准化缓存键"""
        cleaned_name = self._normalize_name(clean_name(name))
        return f"gcs_signed_url:{cleaned_name}"

    def url(self, name: str, parameters=None) -> str:
        if not name:
            return ""
        if parameters:
            return super().url(name, parameters=parameters)

        cache_key = self._get_cache_key(name)
        cached_url = cache.get(cache_key)
        if cached_url:
            return cached_url
        # 缓存未命中时生成签名，并自动按 settings.py 的默认超时时间存入缓存
        signed_url = super().url(name)
        if signed_url:
            cache.set(cache_key, signed_url)
            logger.debug("Generated and cached GCS signed URL for: %s", name)
        return signed_url

    def delete(self, name: str):
        """删除物理文件时，同步从内存中精准剔除该文件的签名缓存"""
        if name:
            try:
                cache.delete(self._get_cache_key(name))
            except Exception:
                pass
        super().delete(name)


def remove_old_photo(photo):
    """删除已被替换的旧图片文件（保留默认头像）。"""
    if photo and photo.name != "user/photos/default.png":
        if default_storage.exists(photo.name):
            default_storage.delete(photo.name)

