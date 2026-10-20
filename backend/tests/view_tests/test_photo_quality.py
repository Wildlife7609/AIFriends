import os
import json
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from types import SimpleNamespace
from unittest.mock import patch, MagicMock
from django.core.cache import caches
from django.contrib.auth.models import User
from django.db import transaction
from django.test import RequestFactory
from rest_framework.test import force_authenticate
from web.models.character import Character
from web.models.friend import Friend
from web.services.agent_service import AgentService
from web.utils.image_models import IMAGE_MODELS, image_request
from web.views.create.character.preview_image import CharacterPreviewImageView
from web.views.user.photo_quality import PhotoQualityView


def _call(view, method, user, data=None):
    caches['throttle'].clear()
    factory = RequestFactory()
    if method == 'post':
        request = factory.post('/x/', data=json.dumps(data or {}), content_type='application/json')
    else:
        request = factory.get('/x/')
    force_authenticate(request, user=user)
    response = view.as_view()(request)
    response.render()
    return response


def _fake_client():
    """A Gemini client whose generate_content records the model and returns no image."""
    client = MagicMock()
    client.models.generate_content.return_value = SimpleNamespace(candidates=[])
    return client


def test_photo_quality_endpoint():
    """
    测试 PhotoQualityView：
    - 默认是 fast。
    - 只接受 fast / hd，传模型名或其他值都返回 400 且不保存。
    - 这是私人设置，不会出现在别人能看到的 UserProfile.to_dict() 里。
    """
    print("=== Testing Photo Quality Endpoint ===")

    with transaction.atomic():
        user = User.objects.create_user(username='tmp_photo_quality', password='x')

        response = _call(PhotoQualityView, 'get', user)
        assert response.status_code == 200 and response.data['data']['photo_quality'] == 'fast', response.data
        print("✅ 默认: fast")

        for bad in ['gemini-nano-banana-2.1', 'HD', '', None]:
            response = _call(PhotoQualityView, 'post', user, {'photo_quality': bad})
            assert response.status_code == 400, (bad, response.data)
        assert _call(PhotoQualityView, 'get', user).data['data']['photo_quality'] == 'fast'
        print("✅ 模型名、大小写不对、空值: 400，设置不变")

        response = _call(PhotoQualityView, 'post', user, {'photo_quality': 'hd'})
        assert response.status_code == 200 and response.data['data']['photo_quality'] == 'hd'
        assert _call(PhotoQualityView, 'get', user).data['data']['photo_quality'] == 'hd'
        print("✅ 保存 hd 后再读取: hd")

        user.userprofile.refresh_from_db()
        assert 'photo_quality' not in user.userprofile.to_dict()
        print("✅ to_dict() 不包含 photo_quality")

        transaction.set_rollback(True)

    print("=== All photo quality endpoint checks passed ===")


def test_image_request_models():
    """fast 用 Flash-Lite（不设思考级别），hd 用 Nano Banana 2.1 + minimal；未知值退回 fast。"""
    print("=== Testing Image Model Mapping ===")

    model, config = image_request('fast')
    assert model == 'gemini-3.1-flash-lite-image' and config.thinking_config is None
    assert config.image_config.aspect_ratio == '3:4' and config.response_modalities == ['IMAGE']
    model, config = image_request('hd')
    assert model == 'gemini-nano-banana-2.1' and config.thinking_config.thinking_level.value.lower() == 'minimal'
    assert image_request('something-else')[0] == IMAGE_MODELS['fast'][0]
    print("✅ fast → Flash-Lite，hd → 2.1 + minimal，未知值 → fast")


def test_photo_quality_reaches_gemini():
    """角色预览图和聊天 📷 照片都按用户的设置选模型。"""
    print("=== Testing Photo Quality Reaches Gemini ===")

    with transaction.atomic():
        user = User.objects.create_user(username='tmp_photo_quality_gen', password='x')
        user.userprofile.photo_quality = 'hd'
        user.userprofile.save(update_fields=['photo_quality'])

        client = _fake_client()
        with patch('web.views.create.character.preview_image.get_user_gemini_key', return_value='k'), \
                patch('web.views.create.character.preview_image.gemini_client', return_value=client):
            _call(CharacterPreviewImageView, 'post', user, {'image_prompt': 'a cat'})
        assert client.models.generate_content.call_args.kwargs['model'] == 'gemini-nano-banana-2.1'
        print("✅ 预览图: hd 用户用 2.1")

        character = Character.objects.create(author=user.userprofile, name='tmp_character')
        friend = Friend.objects.create(me=user.userprofile, character=character)
        for quality, expected in [('hd', 'gemini-nano-banana-2.1'), ('fast', 'gemini-3.1-flash-lite-image')]:
            agent = AgentService(friend=friend, user_message_text='📷', api_key='k',
                                 photo_requested=True, photo_quality=quality)
            agent.notify_parent_saved(None)  # 没有主消息时失败记录直接跳过，不用等 30 秒
            client = _fake_client()
            with patch('web.services.agent_service.gemini_client', return_value=client):
                agent._async_generate_and_save_image('sitting in a cafe')
            assert client.models.generate_content.call_args.kwargs['model'] == expected
            print(f"✅ 聊天照片: {quality} → {expected}")

        transaction.set_rollback(True)

    print("=== All photo quality generation checks passed ===")
