import os
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from datetime import timedelta
from django.contrib.auth.models import User
from django.core.cache import caches
from django.core.management import call_command
from django.db import transaction
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import force_authenticate
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken
from web.views.user.account.logout import LogoutView
from web.views.user.account.refresh_token import RefreshTokenView


def _post(view, cookie=None, user=None):
    caches['throttle'].clear()
    request = RequestFactory().post('/x/', content_type='application/json')
    if cookie:
        request.COOKIES['refresh_token'] = cookie
    if user:
        force_authenticate(request, user=user)
    return view.as_view()(request)


def _refresh(cookie):
    response = _post(RefreshTokenView, cookie)
    new_cookie = response.cookies['refresh_token'].value if 'refresh_token' in response.cookies else None
    return response, new_cookie


def test_refresh_rotates_and_revokes():
    """
    每个 refresh token 只能用一次：刷新后拿到新的，旧的立刻作废。
    这样被复制走的 cookie，在真正的用户下一次刷新后就失效了。
    """
    print("=== Testing Refresh Token Rotation ===")
    with transaction.atomic():
        user = User.objects.create_user(username='tmp_refresh', password='x')
        first = str(RefreshToken.for_user(user))

        response, second = _refresh(first)
        assert response.status_code == 200 and response.data['access'], response.data
        assert second and second != first
        print("✅ 刷新: 200，拿到新的 access token 和新的 refresh cookie")

        response, cookie = _refresh(first)
        assert response.status_code == 401, response.data
        assert cookie == '', "an unusable cookie should be deleted"
        print("✅ 再用旧的 refresh token: 401，并清除 cookie")

        response, third = _refresh(second)
        assert response.status_code == 200 and third not in (first, second)
        print("✅ 用新的 refresh token: 200，继续正常轮换")

        transaction.set_rollback(True)


def test_refresh_needs_a_live_account():
    """签名有效还不够：账号被删除或停用后，它的 token 不能再换到新的登录凭证。"""
    print("=== Testing Refresh For Deleted And Inactive Users ===")
    with transaction.atomic():
        gone = User.objects.create_user(username='tmp_refresh_gone', password='x')
        gone_token = str(RefreshToken.for_user(gone))
        gone.delete()
        response, cookie = _refresh(gone_token)
        assert response.status_code == 401 and cookie == '', response.data
        print("✅ 已删除的账号: 401，并清除 cookie")

        inactive = User.objects.create_user(username='tmp_refresh_inactive', password='x')
        inactive_token = str(RefreshToken.for_user(inactive))
        inactive.is_active = False
        inactive.save(update_fields=['is_active'])
        response, _ = _refresh(inactive_token)
        assert response.status_code == 401, response.data
        print("✅ 已停用的账号: 401")

        response, _ = _refresh('not-a-token')
        assert response.status_code == 401
        print("✅ 伪造的 token: 401")

        transaction.set_rollback(True)


def test_logout_revokes_the_refresh_token():
    """退出登录不只删除浏览器里的 cookie：这个 refresh token 本身也作废，复制走的副本同样不能用。"""
    print("=== Testing Logout Revokes The Token ===")
    with transaction.atomic():
        user = User.objects.create_user(username='tmp_logout', password='x')
        token = str(RefreshToken.for_user(user))

        response = _post(LogoutView, token, user=user)
        assert response.status_code == 200 and response.cookies['refresh_token'].value == ''
        response, _ = _refresh(token)
        assert response.status_code == 401, response.data
        print("✅ 退出后再用同一个 refresh token: 401")

        transaction.set_rollback(True)


def test_flush_removes_only_expired_tokens():
    """每天的定时任务运行 flushexpiredtokens：只删除已过期的 token 记录（连同它的黑名单记录），没过期的保留。"""
    print("=== Testing Expired Token Cleanup ===")
    with transaction.atomic():
        user = User.objects.create_user(username='tmp_flush', password='x')
        live = RefreshToken.for_user(user)
        expired = RefreshToken.for_user(user)
        expired.blacklist()
        OutstandingToken.objects.filter(jti=expired['jti']).update(expires_at=timezone.now() - timedelta(days=1))

        call_command('flushexpiredtokens')
        assert not OutstandingToken.objects.filter(jti=expired['jti']).exists()
        assert not BlacklistedToken.objects.filter(token__jti=expired['jti']).exists()
        assert OutstandingToken.objects.filter(jti=live['jti']).exists()
        print("✅ 过期的 token 和它的黑名单记录都被删除；没过期的保留")

        transaction.set_rollback(True)
