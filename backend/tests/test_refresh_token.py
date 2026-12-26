from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import caches
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

REFRESH_URL = '/api/user/account/refresh_token/'
LOGOUT_URL = '/api/user/account/logout/'
_UNSET = object()

TEST_CACHES = {
    'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'test-default'},
    'throttle': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'test-throttle'},
}


@override_settings(CACHES=TEST_CACHES)
class RefreshTokenAndLogoutTests(TestCase):
    def setUp(self):
        caches['throttle'].clear()

    def _refresh(self, cookie=_UNSET, client=None):
        client = client or self.client
        if cookie is None:
            client.cookies.pop('refresh_token', None)
        elif cookie is not _UNSET:
            client.cookies['refresh_token'] = cookie
        response = client.post(REFRESH_URL, content_type='application/json')
        new_cookie = response.cookies['refresh_token'].value if 'refresh_token' in response.cookies else None
        return response, new_cookie

    def _logout(self, user, cookie=_UNSET, client=None, access=_UNSET):
        client = client or self.client
        if cookie is None:
            client.cookies.pop('refresh_token', None)
        elif cookie is not _UNSET:
            client.cookies['refresh_token'] = cookie
        headers = {}
        if access is _UNSET:
            headers['HTTP_AUTHORIZATION'] = f'Bearer {AccessToken.for_user(user)}'
        elif access is not None:
            headers['HTTP_AUTHORIZATION'] = f'Bearer {access}'
        return client.post(LOGOUT_URL, content_type='application/json', **headers)

    def _assert_refresh_cookie_deleted(self, response):
        self.assertIn('refresh_token', response.cookies)
        cookie = response.cookies['refresh_token']
        self.assertEqual(cookie.value, '')
        self.assertEqual(str(cookie['max-age']), '0')
        self.assertEqual(cookie['path'], '/')

    def _assert_rotated(self, response, new_cookie, user, *previous_tokens):
        self.assertEqual(response.status_code, 200, response.content)
        expected_user_id = str(getattr(user, api_settings.USER_ID_FIELD))

        access_raw = response.json().get('access')
        self.assertTrue(access_raw)
        access = AccessToken(access_raw)
        self.assertEqual(str(access[api_settings.USER_ID_CLAIM]), expected_user_id)

        self.assertTrue(new_cookie)
        self.assertNotIn(new_cookie, previous_tokens)
        refreshed = RefreshToken(new_cookie)
        self.assertEqual(str(refreshed[api_settings.USER_ID_CLAIM]), expected_user_id)

        cookie = response.cookies['refresh_token']
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Lax')
        self.assertEqual(bool(cookie['secure']), not settings.DEBUG)
        self.assertEqual(cookie['path'], '/')

    def _assert_logout_succeeded(self, response):
        self.assertEqual(response.status_code, 200, response.content)
        self._assert_refresh_cookie_deleted(response)

    def test_refresh_rotates_and_revokes(self):
        user = User.objects.create_user(username='tmp_refresh', password='x')
        first = str(RefreshToken.for_user(user))
        self.client.cookies['refresh_token'] = first

        response, second = self._refresh()
        self._assert_rotated(response, second, user, first)

        # Copied old token replayed from another browser must be rejected
        response, _ = self._refresh(cookie=first, client=Client())
        self.assertEqual(response.status_code, 401, response.content)
        payload = response.json()
        self.assertNotIn('result', payload)
        self.assertNotIn('code', payload)
        self.assertTrue(payload.get('msg'))
        self._assert_refresh_cookie_deleted(response)

        # Same browser continues rotating using the cookie set by the previous response
        response, third = self._refresh()
        self._assert_rotated(response, third, user, first, second)

    def test_refresh_rejects_deleted_inactive_and_invalid_tokens(self):
        gone = User.objects.create_user(username='tmp_refresh_gone', password='x')
        gone_token = str(RefreshToken.for_user(gone))
        gone.delete()
        response, _ = self._refresh(cookie=gone_token, client=Client())
        self.assertEqual(response.status_code, 401, response.content)
        self._assert_refresh_cookie_deleted(response)

        inactive = User.objects.create_user(username='tmp_refresh_inactive', password='x')
        inactive_token = str(RefreshToken.for_user(inactive))
        inactive.is_active = False
        inactive.save(update_fields=['is_active'])
        response, _ = self._refresh(cookie=inactive_token, client=Client())
        self.assertEqual(response.status_code, 401, response.content)

        response, _ = self._refresh(cookie='not-a-token', client=Client())
        self.assertEqual(response.status_code, 401)

        response, _ = self._refresh(cookie=None, client=Client())
        self.assertEqual(response.status_code, 401)

        response, _ = self._refresh(cookie='', client=Client())
        self.assertEqual(response.status_code, 401)

        expired_user = User.objects.create_user(username='tmp_refresh_expired', password='x')
        expired_token = RefreshToken.for_user(expired_user)
        expired_token.set_exp(lifetime=timedelta(hours=-1))
        response, _ = self._refresh(cookie=str(expired_token), client=Client())
        self.assertEqual(response.status_code, 401, response.content)
        self._assert_refresh_cookie_deleted(response)

    def test_logout_revokes_the_refresh_token(self):
        user = User.objects.create_user(username='tmp_logout', password='x')
        token = str(RefreshToken.for_user(user))
        access = str(AccessToken.for_user(user))
        self.client.cookies['refresh_token'] = token

        # Unauthenticated or expired access token cannot log out or revoke the refresh token
        expired_access = AccessToken.for_user(user)
        expired_access.set_exp(lifetime=timedelta(hours=-1))
        self.assertEqual(self._logout(user, access=None).status_code, 401)
        self.assertEqual(self._logout(user, access=str(expired_access)).status_code, 401)

        response = self._logout(user, access=access)
        self._assert_logout_succeeded(response)

        # Copied token replayed from another browser must fail after logout
        response, _ = self._refresh(cookie=token, client=Client())
        self.assertEqual(response.status_code, 401, response.content)

        # Repeated logout with the same access token (revoked refresh, invalid cookie, or no cookie) is idempotent
        self._assert_logout_succeeded(self._logout(user, cookie=token, client=Client(), access=access))
        self._assert_logout_succeeded(self._logout(user, cookie='not-a-token', client=Client(), access=access))
        self._assert_logout_succeeded(self._logout(user, access=access))

    def test_logout_only_revokes_current_device_token(self):
        user = User.objects.create_user(username='tmp_logout_devices', password='x')
        device_a_token = str(RefreshToken.for_user(user))
        device_b_token = str(RefreshToken.for_user(user))

        device_a = Client()
        device_b = Client()
        device_a.cookies['refresh_token'] = device_a_token
        device_b.cookies['refresh_token'] = device_b_token

        self._assert_logout_succeeded(self._logout(user, client=device_a))

        response_a, _ = self._refresh(cookie=device_a_token, client=Client())
        self.assertEqual(response_a.status_code, 401, response_a.content)

        response_b, rotated_b = self._refresh(client=device_b)
        self._assert_rotated(response_b, rotated_b, user, device_b_token)

    def test_logout_rejects_mismatched_refresh_cookie(self):
        user_a = User.objects.create_user(username='tmp_logout_a', password='x')
        user_b = User.objects.create_user(username='tmp_logout_b', password='x')
        refresh_b = str(RefreshToken.for_user(user_b))

        session = self.client.session
        session['aifriends_google_connect_intent'] = {'user_id': user_b.pk}
        session.save()
        self.client.cookies['refresh_token'] = refresh_b

        response = self._logout(user_a)
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(response.json().get('code'), 'session_mismatch')
        self.assertNotIn('refresh_token', response.cookies)
        self.assertIn('aifriends_google_connect_intent', self.client.session)

        # User B's refresh token must remain usable
        refresh_res, rotated_b = self._refresh()
        self._assert_rotated(refresh_res, rotated_b, user_b, refresh_b)

    def test_logout_clears_auth_flow_markers(self):
        user = User.objects.create_user(username='tmp_logout_markers', password='x')
        expected_keys = (
            'aifriends_google_bridge',
            'aifriends_google_connect_intent',
            'aifriends_oauth_intents',
            'socialaccount_states',
        )
        session = self.client.session
        for key in expected_keys:
            session[key] = {'dummy': True}
        session['unrelated_key'] = 'keep-me'
        session.save()

        response = self._logout(user)
        self._assert_logout_succeeded(response)
        for key in expected_keys:
            self.assertNotIn(key, self.client.session)
        self.assertEqual(self.client.session.get('unrelated_key'), 'keep-me')

    def test_flush_removes_only_expired_tokens(self):
        user = User.objects.create_user(username='tmp_flush', password='x')
        live_active = RefreshToken.for_user(user)
        live_revoked = RefreshToken.for_user(user)
        live_revoked.blacklist()
        expired_active = RefreshToken.for_user(user)
        expired_revoked = RefreshToken.for_user(user)
        expired_revoked.blacklist()

        past = timezone.now() - timedelta(days=1)
        OutstandingToken.objects.filter(
            jti__in=[expired_active['jti'], expired_revoked['jti']]
        ).update(expires_at=past)

        call_command('flushexpiredtokens')
        self.assertTrue(OutstandingToken.objects.filter(jti=live_active['jti']).exists())
        self.assertTrue(OutstandingToken.objects.filter(jti=live_revoked['jti']).exists())
        self.assertTrue(BlacklistedToken.objects.filter(token__jti=live_revoked['jti']).exists())
        self.assertFalse(OutstandingToken.objects.filter(jti=expired_active['jti']).exists())
        self.assertFalse(OutstandingToken.objects.filter(jti=expired_revoked['jti']).exists())
        self.assertFalse(BlacklistedToken.objects.filter(token__jti=expired_revoked['jti']).exists())
