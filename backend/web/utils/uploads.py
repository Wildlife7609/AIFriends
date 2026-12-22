"""
Checks for images users upload (avatars, character photos, backgrounds, previews).

Uploaded files go to a public bucket, so only real images are accepted: each
file is decoded with Pillow and saved again as a plain JPEG or PNG. Saving it
again drops anything hidden in the file and its EXIF data (such as GPS
location), and the stored file name and type come from us, not the uploader.
"""
from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

from web.utils.errors import BadRequestError

MAX_UPLOAD_MB = 10
ALLOWED_FORMATS = {'JPEG', 'PNG', 'WEBP', 'GIF'}
# 解码前先看像素数，拒绝"小文件、解码后占几 GB 内存"的解压炸弹
MAX_PIXELS = 40_000_000

# 不同用途保存的最大边长（像素）
AVATAR_SIDE = 1024
BACKGROUND_SIDE = 2560
PREVIEW_SIDE = 2048


class InvalidUpload(BadRequestError):
    pass


def _has_transparency(img: Image.Image) -> bool:
    # 前端裁剪后一律是带透明通道的 PNG；只有真的有透明像素（如圆形头像的四角）才保留 PNG，否则存成更小的 JPEG
    if img.mode == 'P' and 'transparency' in img.info:
        return True
    if img.mode not in ('RGBA', 'LA', 'PA'):
        return False
    return img.getchannel('A').getextrema()[0] < 255


def clean_image(uploaded, label: str, max_side: int, field: str | None = None) -> ContentFile:
    """Return the upload as a new JPEG/PNG no larger than max_side, or raise InvalidUpload."""
    def _fail(msg: str):
        raise InvalidUpload(msg, details={field: [msg]} if field else None)

    if uploaded.size > MAX_UPLOAD_MB * 1024 * 1024:
        _fail(f"{label} must be smaller than {MAX_UPLOAD_MB} MB.")
    try:
        with Image.open(uploaded) as img:
            if img.format not in ALLOWED_FORMATS:
                _fail(f"{label} must be a JPEG, PNG, WebP or GIF image.")
            if img.width * img.height > MAX_PIXELS:
                _fail(f"{label} is too large. Please use an image under 40 megapixels.")
            img.load()  # 完整解码一次，损坏或伪装的文件会在这里报错
            img = ImageOps.exif_transpose(img)  # 按拍摄方向摆正（重新保存后 EXIF 会被去掉）
            img.thumbnail((max_side, max_side))

            buffer = BytesIO()
            if _has_transparency(img):
                img.convert('RGBA').save(buffer, 'PNG', optimize=True)
                ext = 'png'
            else:
                img.convert('RGB').save(buffer, 'JPEG', quality=88, optimize=True)
                ext = 'jpg'
    except InvalidUpload:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError):
        _fail(f"{label} must be a JPEG, PNG, WebP or GIF image.")
    # 扩展名由我们决定，upload_to 会据此生成存储路径
    return ContentFile(buffer.getvalue(), name=f'upload.{ext}')


def cleaned_upload(request, field: str, label: str, max_side: int) -> ContentFile | None:
    """The cleaned image for request.FILES[field], or None if that field wasn't uploaded."""
    uploaded = request.FILES.get(field)
    return clean_image(uploaded, label, max_side, field=field) if uploaded else None
