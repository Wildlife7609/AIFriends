import os
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from django.contrib.auth.models import User
from django.core.cache import caches
from django.db import transaction
from django.test import override_settings
from web.views.account import RegisterView
from tests.helpers import call_view


def test_registration_switch():
    """注册由 ALLOW_REGISTRATION 控制：关闭时拒绝且不创建用户；打开时能注册。"""
    print("=== Testing Registration Switch ===")
    with transaction.atomic():
        caches['throttle'].clear()
        data = {'username': 'tmp_register_user', 'password': 'test-pass-123'}

        with override_settings(ALLOW_REGISTRATION=False):
            response = call_view(RegisterView, 'post', data=data)
        assert response.status_code == 400 and 'result' not in response.data and not User.objects.filter(username='tmp_register_user').exists()
        print("✅ 关闭时: 拒绝注册，没有创建用户")

        with override_settings(ALLOW_REGISTRATION=True):
            response = call_view(RegisterView, 'post', data=data)
        assert response.status_code == 200 and 'result' not in response.data and User.objects.filter(username='tmp_register_user').exists(), response.data
        print("✅ 打开时: 注册成功")

        caches['throttle'].clear()
        transaction.set_rollback(True)


if __name__ == '__main__':
    test_registration_switch()
