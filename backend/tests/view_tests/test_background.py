import os
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from io import BytesIO
from unittest.mock import patch
from PIL import Image
from google.genai import types as genai_types
from django.contrib.auth.models import User
from django.core.cache import caches
from django.core.files.storage import InMemoryStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.test import RequestFactory
from rest_framework.test import force_authenticate
from web.models.user import UserProfile
from web.utils.gemini_key import save_user_gemini_key
from web.views.user.background import BackgroundView, BackgroundGenerateView
from tests.helpers import FAKE_KEY, FAKE_IMAGE_BYTES, FakeGenaiClient, call_view, free_tier_image_error


def _png(width=64, height=36) -> SimpleUploadedFile:
    buffer = BytesIO()
    Image.new('RGB', (width, height), (250, 180, 60)).save(buffer, 'PNG')
    return SimpleUploadedFile('bg.png', buffer.getvalue(), content_type='image/png')


def _upload(user, **fields):
    request = RequestFactory().post('/test/', data=fields)  # multipart, like the browser's FormData
    force_authenticate(request, user=user)
    return BackgroundView.as_view()(request)


def _generate(user, data):
    caches['throttle'].clear()  # 限流计数跨运行保留，回滚后用户 ID 会被复用
    return call_view(BackgroundGenerateView, 'post', user, data)


def _patched_storage():
    """上传存进内存而不是磁盘；被替换的旧图在"事务提交"时删除，测试里立即执行。"""
    storage = InMemoryStorage()
    field = UserProfile._meta.get_field('background_image')
    return storage, (
        patch.object(field, 'storage', storage),
        patch('web.views.utils.photo.default_storage', storage),
        patch('web.views.user.background.transaction.on_commit', lambda fn: fn()),
    )


def test_background_settings():
    """
    测试 BackgroundView 的设置部分：
    - 默认是明亮油彩（street）、纱为空（用预设自己的浓度）。
    - 只接受已知的预设；还没有图片时不能选 custom。
    - 纱只接受 0–90 的整数（0 也可以，页面会提示文字可能看不清），传空值恢复为预设的默认浓度。
    - 背景设置不出现在公开的 to_dict() 里（别人看你的主页时看不到）。
    """
    print("=== Testing Background Settings ===")
    with transaction.atomic():
        user = User.objects.create_user(username='tmp_bg_settings', password='x')

        data = call_view(BackgroundView, 'get', user).data['data']
        assert data == {'preset': 'street', 'veil': None, 'image': ''}, data
        print("✅ 默认: street，纱为空，没有图片")

        data = call_view(BackgroundView, 'post', user, {'preset': 'cats', 'veil': 60}).data['data']
        assert data['preset'] == 'cats' and data['veil'] == 60, data
        print("✅ 选预设 cats、纱 60%: 已保存")

        for bad in ({'preset': 'nope'}, {'preset': 'auto'}, {'preset': 'custom'}, {'veil': -5}, {'veil': 95}, {'veil': 'thick'}):
            response = call_view(BackgroundView, 'post', user, bad)
            assert response.status_code == 400, (bad, response.data)
        profile = UserProfile.objects.get(user=user)
        assert (profile.background_preset, profile.background_veil) == ('cats', 60)
        print("✅ 未知预设、没图选 custom、纱超出 0–90 或不是数字: 都是 400，设置不变")

        data = call_view(BackgroundView, 'post', user, {'veil': 0}).data['data']
        assert data['veil'] == 0, data
        print("✅ 纱 0%（完全不遮）: 可以保存")

        data = call_view(BackgroundView, 'post', user, {'veil': None}).data['data']
        assert data['veil'] is None and data['preset'] == 'cats', data
        print("✅ 纱传空值: 恢复为预设自己的浓度")

        assert not any(k.startswith('background') for k in profile.to_dict()), profile.to_dict()
        print("✅ 公开的 to_dict() 里没有背景设置")
        transaction.set_rollback(True)


def test_background_image_upload():
    """
    测试上传自己的背景图：
    - 上传后自动切到 custom，图片被重新保存为 JPEG，最长边不超过 3840（4K 屏原生显示也够清楚）。
    - 再次上传会替换，并删除旧文件；不是图片的文件被拒绝。
    - DELETE 删除图片和文件，并从 custom 回到默认的 street。
    """
    print("=== Testing Background Image Upload ===")
    storage, patches = _patched_storage()
    with transaction.atomic(), patches[0], patches[1], patches[2]:
        user = User.objects.create_user(username='tmp_bg_upload', password='x')

        response = _upload(user, image=_png(5000, 2500))
        assert response.status_code == 200 and response.data['data']['preset'] == 'custom', response.data
        first = UserProfile.objects.get(user=user).background_image.name
        assert first.startswith(f'user/backgrounds/{user.id}_') and first.endswith('.jpg'), first
        with Image.open(storage.open(first)) as saved:
            assert max(saved.size) == 3840, saved.size
        print(f"✅ 上传后切到 custom，存成 JPEG（{first}），5000px 缩到 3840px")

        _upload(user, image=_png())
        second = UserProfile.objects.get(user=user).background_image.name
        assert second != first and storage.exists(second) and not storage.exists(first)
        print("✅ 再次上传: 换成新图，旧文件已删除")

        fake = SimpleUploadedFile('bg.png', b'<script>alert(1)</script>', content_type='image/png')
        response = _upload(user, image=fake)
        assert response.status_code == 400 and UserProfile.objects.get(user=user).background_image.name == second
        print("✅ 伪装成图片的文件: 400，原来的图不变")

        request = RequestFactory().delete('/test/')
        force_authenticate(request, user=user)
        data = BackgroundView.as_view()(request).data['data']
        assert data == {'preset': 'street', 'veil': None, 'image': ''} and not storage.exists(second), data
        print("✅ 删除: 文件已删除，从 custom 回到 street")
        transaction.set_rollback(True)


def test_account_deletion_removes_background():
    """删除账号时，自定义背景图和头像一样被删掉（signals.cleanup_user_assets，事务提交后在后台线程里删）。"""
    print("=== Testing Account Deletion Removes Background ===")
    storage, patches = _patched_storage()
    with transaction.atomic(), patches[0], \
            patch('web.signals.default_storage', storage), \
            patch('web.signals.transaction.on_commit', lambda fn: fn()), \
            patch('web.signals._cleanup_executor.submit', lambda fn, *args: fn(*args)):
        user = User.objects.create_user(username='tmp_bg_delete', password='x')
        _upload(user, image=_png())
        name = UserProfile.objects.get(user=user).background_image.name
        assert storage.exists(name)

        user.delete()
        assert not storage.exists(name), name
        print(f"✅ 删除账号: 背景图 {name} 已删除")
        transaction.set_rollback(True)


def test_background_generate():
    """
    测试 AI 生成背景（用假的 Gemini，不花钱）：
    - 用用户自己的 Key、16:9、按风格模板 + 用户的描述生成，只返回预览，不保存。
    - 没写描述时用这个风格的默认场景；选"不限风格"(any) 时只按描述画，描述必填。
    - 未知风格、描述太长: 400；没有 Key: gemini_key_missing；免费 Key: gemini_paid_required。
    """
    print("=== Testing Background Generate ===")
    storage, patches = _patched_storage()
    with transaction.atomic(), patches[0], patches[1], patches[2]:
        user = User.objects.create_user(username='tmp_bg_generate', password='x')

        response = _generate(user, {'style': 'oil'})
        assert response.status_code == 400 and response.data['code'] == 'gemini_key_missing', response.data
        print("✅ 没有 Key: gemini_key_missing")

        save_user_gemini_key(user, FAKE_KEY)
        client = FakeGenaiClient(image=FAKE_IMAGE_BYTES)
        with patch('web.views.user.background.gemini_client', lambda key: client):
            response = _generate(user, {'style': 'oil', 'description': 'a sunny street in Lisbon'})
            assert response.status_code == 200 and response.data['image_base64'].startswith('data:image/jpeg;base64,')
            call = client.calls[0]
            assert call['model'] == 'gemini-3.1-flash-lite-image' and call['config'].image_config.aspect_ratio == '16:9', call
            assert not call['config'].image_config.image_size, call['config']  # Lite only draws 1K
            assert 'impasto oil painting' in call['contents'] and 'a sunny street in Lisbon' in call['contents'], call
            print("✅ 生成 (默认 Fast): Lite、16:9，提示词 = 油彩风格 + 用户的描述，返回 JPEG 预览图")

            _generate(user, {'style': 'ukiyoe'})
            assert 'Mount Fuji' in client.calls[1]['contents'], client.calls[1]['contents']
            print("✅ 没写描述: 用这个风格的默认场景")

            _generate(user, {'style': 'any', 'description': 'a lighthouse on a cliff'})
            contents = client.calls[2]['contents']
            assert contents.startswith('a lighthouse on a cliff.') and 'painting' not in contents, contents
            print("✅ 不限风格 (any): 只按描述画，提示词里没有任何风格词")

            _generate(user, {'style': 'oil', 'quality': 'hd'})
            call = client.calls[3]
            assert call['model'] == 'gemini-nano-banana-2.1', call['model']
            assert call['config'].image_config.image_size == '2K' and call['config'].image_config.aspect_ratio == '16:9'
            assert call['config'].thinking_config.thinking_level == genai_types.ThinkingLevel.MINIMAL, call['config']
            print("✅ HD: Nano Banana 2.1、2K、16:9、最低思考档")

            for bad in ({'style': 'pixel'}, {'style': 'oil', 'description': 'x' * 201}, {'style': 'any'},
                        {'style': 'oil', 'quality': '4k'}):
                assert _generate(user, bad).status_code == 400, bad
            assert len(client.calls) == 4
            print("✅ 未知风格、描述超过 200 字、any 却没写描述、未知画质: 400，没有调用 Gemini")

        assert UserProfile.objects.get(user=user).background_image.name in ('', None)
        assert storage.listdir('') == ([], []), storage.listdir('')
        print("✅ 生成只是预览: 数据库里没有记录，存储里也没有多出任何文件")

        with patch('web.views.user.background.gemini_client', lambda key: FakeGenaiClient(error=free_tier_image_error())):
            response = _generate(user, {'style': 'oil'})
        assert response.data['code'] == 'gemini_paid_required', response.data
        print("✅ 免费 Key: gemini_paid_required")
        transaction.set_rollback(True)


if __name__ == '__main__':
    test_background_settings()
    test_background_image_upload()
    test_account_deletion_removes_background()
    test_background_generate()
