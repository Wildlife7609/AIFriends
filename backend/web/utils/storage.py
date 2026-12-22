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


def resolve_image_url(output: str | None) -> str:
    """
    解析图片消息的 output 为最新、有效的可访问 URL。
    支持处理：
    1. 相对路径 (如 'selfies/uuid.jpg')
    2. 旧的带有效期的 GCS 私有签名 URL (提取 'selfies/uuid.jpg' 并重新签名)
    3. 本地存储 URL (如 '/media/selfies/uuid.jpg')
    """
    if not output:
        return ""

    if 'selfies/' in output:
        filename = output.split('selfies/', 1)[1].split('?')[0].split('#')[0]
        storage_path = f"selfies/{filename}"
        try:
            return default_storage.url(storage_path)
        except Exception as e:
            logger.warning("Failed to resolve storage URL for %s: %s", storage_path, e)
            return output

    if output.startswith(('http://', 'https://', '/')):
        return output

    try:
        return default_storage.url(output)
    except Exception:
        return output


def remove_old_photo(photo):
    """删除已被替换的旧图片文件（保留默认头像）。"""
    if photo and photo.name != "user/photos/default.png":
        if default_storage.exists(photo.name):
            default_storage.delete(photo.name)

