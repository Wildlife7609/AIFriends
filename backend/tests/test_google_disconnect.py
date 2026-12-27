import time

from django.contrib.auth.models import User
from django.core.cache import caches
from django.test import Client, TestCase, override_settings
from allauth.socialaccount.models import SocialAccount
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from web.services.google_auth import CONNECT_INTENT_MARKER, REAUTH_VERIFIED_MARKER


@override_settings(GOOGLE_LOGIN_ENABLED=True, ALLOW_REGISTRATION=True)
class GoogleDisconnectTests(TestCase):
    def setUp(self):
        caches['throttle'].clear()

    def _auth_headers(self, user, refresh=None):
        token = str((refresh or RefreshToken.for_user(user)).access_token)
        return {'HTTP_AUTHORIZATION': f'Bearer {token}'}

    def test_password_plus_google_disconnect_revokes_old_tokens_and_reissues_fresh_one(self):
        user = User.objects.create_user(username='alice', password='StrongPassword!2026')
        SocialAccount.objects.create(
            user=user,
            provider='google',
            uid='alice-sub-1',
            extra_data={'email': 'alice@example.invalid'},
        )
        old_refresh = RefreshToken.for_user(user)
        other_device_refresh = RefreshToken.for_user(user)

        client = Client()
        session = client.session
        session[CONNECT_INTENT_MARKER] = {'user_id': user.id, 'token': 'stale', 'issued_at': time.time()}
        session[REAUTH_VERIFIED_MARKER] = {'user_id': user.id, 'sub': 'alice-sub-1', 'purpose': 'set_password', 'verified_at': time.time()}
        session.save()

        res = client.post(
            '/api/user/account/google/disconnect/',
            data={'password': 'StrongPassword!2026'},
            content_type='application/json',
            **self._auth_headers(user, old_refresh),
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertNotIn('result', body)
        self.assertTrue(body['data']['access_token'])
        self.assertEqual(
            body['data']['auth_methods'],
            {'password': True, 'google': {'enabled': True, 'connected': False, 'email': None}},
        )

        # SocialAccount removed
        self.assertFalse(SocialAccount.objects.filter(user=user, provider='google').exists())

        # Session markers cleared
        self.assertNotIn(CONNECT_INTENT_MARKER, client.session)
        self.assertNotIn(REAUTH_VERIFIED_MARKER, client.session)

        # All old refresh tokens are blacklisted
        self.assertTrue(BlacklistedToken.objects.filter(token__jti=old_refresh['jti']).exists())
        self.assertTrue(BlacklistedToken.objects.filter(token__jti=other_device_refresh['jti']).exists())

        # Reissued refresh token cookie is NOT blacklisted and belongs to the same user
        cookie = res.cookies['refresh_token']
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Lax')
        new_refresh = RefreshToken(cookie.value)
        self.assertEqual(str(new_refresh['user_id']), str(user.id))
        self.assertFalse(BlacklistedToken.objects.filter(token__jti=new_refresh['jti']).exists())

    def test_wrong_password_rejected_without_disconnecting(self):
        user = User.objects.create_user(username='bob', password='StrongPassword!2026')
        SocialAccount.objects.create(user=user, provider='google', uid='bob-sub-1')

        res = Client().post(
            '/api/user/account/google/disconnect/',
            data={'password': 'WrongPassword!2026'},
            content_type='application/json',
            **self._auth_headers(user),
        )
        self.assertEqual(res.status_code, 400)
        self.assertTrue(SocialAccount.objects.filter(user=user, provider='google').exists())

    def test_google_only_user_cannot_disconnect_last_method(self):
        user = User.objects.create_user(username='google_solo', password=None)
        SocialAccount.objects.create(user=user, provider='google', uid='solo-sub-1')

        res = Client().post(
            '/api/user/account/google/disconnect/',
            data={'password': ''},
            content_type='application/json',
            **self._auth_headers(user),
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn('Set a password before disconnecting Google', res.json()['msg'])
        self.assertTrue(SocialAccount.objects.filter(user=user, provider='google').exists())

    @override_settings(GOOGLE_LOGIN_ENABLED=False)
    def test_disconnect_when_google_disabled_respects_usable_methods_invariant(self):
        pw_user = User.objects.create_user(username='pw_and_g', password='StrongPassword!2026')
        SocialAccount.objects.create(user=pw_user, provider='google', uid='pw-g-sub')

        res_ok = Client().post(
            '/api/user/account/google/disconnect/',
            data={'password': 'StrongPassword!2026'},
            content_type='application/json',
            **self._auth_headers(pw_user),
        )
        self.assertEqual(res_ok.status_code, 200)
        self.assertFalse(SocialAccount.objects.filter(user=pw_user, provider='google').exists())

        solo_user = User.objects.create_user(username='solo_disabled', password=None)
        SocialAccount.objects.create(user=solo_user, provider='google', uid='solo-disabled-sub')

        res_blocked = Client().post(
            '/api/user/account/google/disconnect/',
            data={'password': ''},
            content_type='application/json',
            **self._auth_headers(solo_user),
        )
        self.assertEqual(res_blocked.status_code, 400)
        self.assertTrue(SocialAccount.objects.filter(user=solo_user, provider='google').exists())

    def test_disconnect_without_google_connected_returns_400(self):
        user = User.objects.create_user(username='no_google', password='StrongPassword!2026')
        res = Client().post(
            '/api/user/account/google/disconnect/',
            data={'password': 'StrongPassword!2026'},
            content_type='application/json',
            **self._auth_headers(user),
        )
        self.assertEqual(res.status_code, 400)

    def test_disconnect_is_rate_limited_per_user(self):
        user = User.objects.create_user(username='throttled_u', password='StrongPassword!2026')
        SocialAccount.objects.create(user=user, provider='google', uid='throttled-sub')
        headers = self._auth_headers(user)
        client = Client()
        for _ in range(5):
            r = client.post(
                '/api/user/account/google/disconnect/',
                data={'password': 'wrong'},
                content_type='application/json',
                **headers,
            )
            self.assertEqual(r.status_code, 400)
        r6 = client.post(
            '/api/user/account/google/disconnect/',
            data={'password': 'wrong'},
            content_type='application/json',
            **headers,
        )
        self.assertEqual(r6.status_code, 429)
        self.assertEqual(r6.json()['code'], 'throttled')

    def test_non_object_json_body_returns_400_not_500(self):
        user = User.objects.create_user(username='json_list_u', password='StrongPassword!2026')
        SocialAccount.objects.create(user=user, provider='google', uid='json-list-sub')
        headers = self._auth_headers(user)
        client = Client()

        r_disc = client.post(
            '/api/user/account/google/disconnect/',
            data='[]',
            content_type='application/json',
            **headers,
        )
        self.assertEqual(r_disc.status_code, 400)

        r_conn = client.post(
            '/api/user/account/google/connect/init/',
            data='[]',
            content_type='application/json',
            **headers,
        )
        self.assertEqual(r_conn.status_code, 400)
