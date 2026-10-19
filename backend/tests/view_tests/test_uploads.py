import os
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from io import BytesIO
from types import SimpleNamespace

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.test import RequestFactory
from PIL import Image
from rest_framework.test import force_authenticate

from web.models.character import Character
from web.utils.uploads import InvalidUpload, clean_image
from web.views.create.character.create import CharacterCreateView
from web.views.user.profile.update import UpdateProfileView


def _image_bytes(size=(64, 64), mode='RGB', fmt='PNG', color=(200, 50, 50), exif=None) -> bytes:
    buffer = BytesIO()
    image = Image.new(mode, size, color)
    if exif is not None:
        image.save(buffer, fmt, exif=exif)
    else:
        image.save(buffer, fmt)
    return buffer.getvalue()


def _upload(content: bytes, name='photo.png', content_type='image/png'):
    return SimpleUploadedFile(name, content, content_type=content_type)


def _rejected(upload) -> str:
    try:
        clean_image(upload, 'Photo', 1024)
    except InvalidUpload as e:
        return e.msg
    raise AssertionError('should have been rejected')


def test_clean_image_rejects_non_images():
    """伪装成图片的网页、SVG、超大文件、解压炸弹都被拒绝。"""
    print("=== Testing Upload Rejections ===")
    html = b'<html><script>alert(1)</script></html>'
    assert 'JPEG, PNG, WebP or GIF' in _rejected(_upload(html, 'avatar.png'))
    print("✅ 改了扩展名的 HTML 网页: 拒绝")

    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    assert 'JPEG, PNG, WebP or GIF' in _rejected(_upload(svg, 'avatar.svg', 'image/svg+xml'))
    print("✅ SVG（可以带脚本）: 拒绝")

    big = SimpleNamespace(size=11 * 1024 * 1024)
    assert 'smaller than 10 MB' in _rejected(big)
    print("✅ 超过 10 MB: 拒绝（不用读取内容）")

    bomb = _image_bytes(size=(10000, 5000), mode='L', color=0)  # 5000 万像素，压缩后只有几十 KB
    assert len(bomb) < 1024 * 1024 and '40 megapixels' in _rejected(_upload(bomb))
    print(f"✅ 解压炸弹（文件 {len(bomb) // 1024} KB、5000 万像素）: 解码前就拒绝")

    truncated = _image_bytes()[:40]
    assert 'JPEG, PNG, WebP or GIF' in _rejected(_upload(truncated))
    print("✅ 损坏的图片: 拒绝")


def test_clean_image_resaves_safely():
    """合格的图片会重新保存：去掉 EXIF（如 GPS）、按用途缩小、只有真的透明才保留 PNG。"""
    print("=== Testing Upload Re-encoding ===")
    exif = Image.Exif()
    exif[0x8825] = {2: (37, 46, 30)}  # GPSInfo: 纬度
    exif[0x010F] = 'PhoneMaker'
    photo = clean_image(_upload(_image_bytes(size=(3000, 2000), fmt='JPEG', exif=exif), 'IMG.JPG'), 'Photo', 1024)
    with Image.open(photo) as img:
        assert img.format == 'JPEG' and max(img.size) == 1024, (img.format, img.size)
        assert not img.getexif(), dict(img.getexif())
    assert photo.name.endswith('.jpg')
    print("✅ 带 GPS 的 JPEG: 重新保存为 JPEG，EXIF 已去掉，缩小到 1024")

    opaque = clean_image(_upload(_image_bytes(mode='RGBA', color=(10, 20, 30, 255))), 'Background', 2560)
    assert opaque.name.endswith('.jpg')
    print("✅ 不透明的 PNG（前端裁剪的背景图）: 存成更小的 JPEG")

    round_avatar = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
    round_avatar.paste((255, 0, 0, 255), (16, 16, 48, 48))
    buffer = BytesIO()
    round_avatar.save(buffer, 'PNG')
    kept = clean_image(_upload(buffer.getvalue()), 'Photo', 1024)
    assert kept.name.endswith('.png')
    print("✅ 有透明部分的 PNG（圆形头像）: 保留 PNG")


def _multipart(view, user, data):
    request = RequestFactory().post('/test/', data=data)  # 带文件时自动使用 multipart
    force_authenticate(request, user=user)
    return view.as_view()(request)


def test_views_reject_bad_uploads():
    """上传接口收到非图片时返回 400 和原因，且不保存任何东西。"""
    print("=== Testing Upload Views ===")
    fake = lambda name: _upload(b'<html>phishing</html>', name, 'text/html')
    with transaction.atomic():
        user = User.objects.create_user(username='tmp_upload_user', password='x')
        response = _multipart(CharacterCreateView, user, {
            'name': 'tmp', 'profile': 'tmp',
            'photo': fake('a.png'), 'background_image': _upload(_image_bytes(), 'b.png'),
        })
        assert response.status_code == 400 and 'Photo must be' in response.data['msg'], response.data
        assert not Character.objects.filter(author__user=user).exists()
        print(f"✅ 创建角色时头像是网页: 400 \"{response.data['msg']}\"，没有创建角色")

        old_photo = user.userprofile.photo.name
        response = _multipart(UpdateProfileView, user, {'username': 'tmp_upload_user', 'profile': 'x', 'photo': fake('me.html')})
        user.userprofile.refresh_from_db()
        assert response.status_code == 400 and user.userprofile.photo.name == old_photo, response.data
        print("✅ 更新个人头像时上传网页: 400，头像不变")
        transaction.set_rollback(True)


if __name__ == '__main__':
    test_clean_image_rejects_non_images()
    test_clean_image_resaves_safely()
    test_views_reject_bad_uploads()
