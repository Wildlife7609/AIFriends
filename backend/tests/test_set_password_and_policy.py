import time
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

import jwt
from django.contrib.auth.models import User
from django.core.cache import caches
from django.test import Client, TestCase, override_settings
from allauth.socialaccount.models import SocialAccount
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from web.services.google_auth import REAUTH_INTENT_MARKER, REAUTH_VERIFIED_MARKER

GOOGLE = {
    'google': {
        'APP': {'client_id': 'test-client', 'secret': 'test-secret', 'key': ''},
        'SCOPE': ['openid', 'profile', 'email'],
        'OAUTH_PKCE_ENABLED': True,
    }
}


@override_settings(GOOGLE_LOGIN_ENABLED=True, ALLOW_REGISTRATION=True, SOCIALACCOUNT_PROVIDERS=GOOGLE)
class SetPasswordAndPolicyTests(TestCase):
    def setUp(self):
        caches['throttle'].clear()

    def _browser(self):
        return Client(enforce_csrf_checks=True)

    def _auth_headers(self, user, refresh=None):
        token = str((refresh or RefreshToken.for_user(user)).access_token)
        return {'HTTP_AUTHORIZATION': f'Bearer {token}'}

    def _start_reauth(self, client, user):
        init_res = client.post(
            '/api/user/account/google/reauth/init/',
            data={},
            content_type='application/json',
            **self._auth_headers(user),
        )
        self.assertEqual(init_res.status_code, 200)
        payload = init_res.json()['data']
        start_res = client.post(
            '/accounts/google/reauth/',
            {
                'csrfmiddlewaretoken': payload['csrf_token'],
                'reauth_token': payload['reauth_token'],
            },
        )
        self.assertEqual(start_res.status_code, 302)
        query = parse_qs(urlsplit(start_res['Location']).query)
        state = query['state'][0]
        nonce = client.session['socialaccount_states'][state][0]['aifriends_nonce']
        self.assertEqual(query['nonce'], [nonce])
        self.assertEqual(query['prompt'], ['select_account'])
        self.assertEqual(query['max_age'], ['0'])
        self.assertEqual(query['code_challenge_method'], ['S256'])
        return state, nonce

    def _finish_callback(self, client, state, nonce, subject='reauth-sub', email='solo@example.invalid', auth_time='now', **claims):
        now = int(time.time())
        payload = {
            'iss': 'https://accounts.google.com',
            'aud': 'test-client',
            'sub': subject,
            'email': email,
            'email_verified': True,
            'nonce': nonce,
            'iat': now,
            'exp': now + 300,
            **claims,
        }
        if auth_time == 'now':
            payload['auth_time'] = now
        elif auth_time is not None:
            payload['auth_time'] = auth_time

        token = jwt.encode(
            payload,
            'synthetic-key-not-a-real-google-token-123456789',
            algorithm='HS256',
        )
        with patch(
            'allauth.socialaccount.providers.oauth2.client.OAuth2Client.get_access_token',
            return_value={'access_token': 'synthetic', 'id_token': token, 'token_type': 'Bearer'},
        ):
            return client.get('/accounts/google/login/callback/', {'state': state, 'code': 'synthetic'})

    # -- Unified Password Policy ------------------------------------------------

    def test_register_enforces_unified_password_policy_and_rejects_outer_spaces(self):
        client = Client()
        weak_cases = [
            'short7!',             # < 8 chars
            '12345678',            # numeric only
            'password123',         # common password
            'alice_user123',       # similar to username
            ' ' * 10,              # whitespace only
            '    a    ',           # padded with leading/trailing spaces
            ' LeadingSpace!2026',  # leading space
            'TrailingSpace!2026 ', # trailing space
            'A' * 129,             # > 128 chars
        ]
        for pw in weak_cases:
            caches['throttle'].clear()
            res = client.post(
                '/api/user/account/register/',
                data={'username': 'alice_user', 'password': pw},
                content_type='application/json',
            )
            self.assertEqual(res.status_code, 400, f'Expected 400 for invalid password {pw!r}')

        # Internal spaces (passphrase) are allowed and preserved
        caches['throttle'].clear()
        passphrase = 'My Space Pass! 2026'
        ok = client.post(
            '/api/user/account/register/',
            data={'username': 'alice_user', 'password': passphrase},
            content_type='application/json',
        )
        self.assertEqual(ok.status_code, 200)

        # Login rejects leading/trailing spaces instead of silently trimming
        caches['throttle'].clear()
        bad_login = client.post(
            '/api/user/account/login/',
            data={'username': 'alice_user', 'password': f' {passphrase} '},
            content_type='application/json',
        )
        self.assertEqual(bad_login.status_code, 400)

        good_login = client.post(
            '/api/user/account/login/',
            data={'username': 'alice_user', 'password': passphrase},
            content_type='application/json',
        )
        self.assertEqual(good_login.status_code, 200)

        # Change password rejects leading/trailing spaces on both old_password and new_password
        user = User.objects.get(username='alice_user')
        caches['throttle'].clear()
        bad_old = client.post(
            '/api/user/account/change_password/',
            data={'old_password': f' {passphrase}', 'new_password': 'Another Pass! 2026'},
            content_type='application/json',
            **self._auth_headers(user),
        )
        self.assertEqual(bad_old.status_code, 400)

        bad_new = client.post(
            '/api/user/account/change_password/',
            data={'old_password': passphrase, 'new_password': 'Another Pass! 2026 '},
            content_type='application/json',
            **self._auth_headers(user),
        )
        self.assertEqual(bad_new.status_code, 400)

    def test_change_password_enforces_policy_revokes_old_tokens_and_reissues(self):
        user = User.objects.create_user(username='changepw_u', password='OldStrongPassword!1')
        old_refresh = RefreshToken.for_user(user)
        other_refresh = RefreshToken.for_user(user)
        client = Client()

        # Weak password rejected
        weak = client.post(
            '/api/user/account/change_password/',
            data={'old_password': 'OldStrongPassword!1', 'new_password': '12345678'},
            content_type='application/json',
            **self._auth_headers(user, old_refresh),
        )
        self.assertEqual(weak.status_code, 400)

        # Strong password succeeds, revokes all old refresh tokens, reissues fresh one
        ok = client.post(
            '/api/user/account/change_password/',
            data={'old_password': 'OldStrongPassword!1', 'new_password': 'NewStrongPassword!2'},
            content_type='application/json',
            **self._auth_headers(user, old_refresh),
        )
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(ok.json()['data']['access_token'])
        self.assertTrue(BlacklistedToken.objects.filter(token__jti=old_refresh['jti']).exists())
        self.assertTrue(BlacklistedToken.objects.filter(token__jti=other_refresh['jti']).exists())

        new_refresh = RefreshToken(ok.cookies['refresh_token'].value)
        self.assertEqual(str(new_refresh['user_id']), str(user.id))
        self.assertFalse(BlacklistedToken.objects.filter(token__jti=new_refresh['jti']).exists())

    # -- Google Re-Auth -> Set Password ----------------------------------------

    def test_passwordless_user_completes_reauth_and_sets_password(self):
        user = User.objects.create_user(username='google_solo_u', password=None)
        SocialAccount.objects.create(
            user=user,
            provider='google',
            uid='solo-reauth-sub',
            extra_data={'email': 'solo@example.invalid'},
        )
        old_refresh = RefreshToken.for_user(user)
        client = self._browser()

        # Before reauth, get_user_info reports reauth_set_password_valid=False
        info_before = client.get('/api/user/account/get_user_info/', **self._auth_headers(user, old_refresh))
        self.assertEqual(info_before.status_code, 200)
        self.assertFalse(info_before.json()['data']['reauth_set_password_valid'])

        state, nonce = self._start_reauth(client, user)
        # Anonymous callback (no Django login session)
        self.assertNotIn('_auth_user_id', client.session)

        cb = self._finish_callback(client, state, nonce, subject='solo-reauth-sub', email='solo@example.invalid')
        self.assertEqual(cb.status_code, 302)
        self.assertEqual(cb['Location'], '/profile?google_reauth=verified#security')
        self.assertNotIn('_auth_user_id', client.session)
        self.assertIn(REAUTH_VERIFIED_MARKER, client.session)

        # get_user_info now reports reauth_set_password_valid=True
        info_after = client.get('/api/user/account/get_user_info/', **self._auth_headers(user, old_refresh))
        self.assertEqual(info_after.status_code, 200)
        self.assertTrue(info_after.json()['data']['reauth_set_password_valid'])

        # Weak password fails WITHOUT destroying the Re-Auth marker
        weak = client.post(
            '/api/user/account/set_password/',
            data={'new_password': '12345678'},
            content_type='application/json',
            **self._auth_headers(user, old_refresh),
        )
        self.assertEqual(weak.status_code, 400)
        self.assertIn(REAUTH_VERIFIED_MARKER, client.session)

        # Strong password succeeds, revokes old tokens, reissues fresh token, clears marker
        ok = client.post(
            '/api/user/account/set_password/',
            data={'new_password': 'BrandNewStrong!2026'},
            content_type='application/json',
            **self._auth_headers(user, old_refresh),
        )
        self.assertEqual(ok.status_code, 200)
        data = ok.json()['data']
        self.assertTrue(data['access_token'])
        self.assertTrue(data['has_usable_password'])
        self.assertTrue(data['auth_methods']['password'])
        self.assertFalse(data['reauth_set_password_valid'])
        self.assertNotIn(REAUTH_VERIFIED_MARKER, client.session)

        self.assertTrue(BlacklistedToken.objects.filter(token__jti=old_refresh['jti']).exists())
        new_refresh = RefreshToken(ok.cookies['refresh_token'].value)
        self.assertEqual(str(new_refresh['user_id']), str(user.id))
        self.assertFalse(BlacklistedToken.objects.filter(token__jti=new_refresh['jti']).exists())

        user.refresh_from_db()
        self.assertTrue(user.has_usable_password())
        self.assertTrue(user.check_password('BrandNewStrong!2026'))

        # Replay fails
        replay = client.post(
            '/api/user/account/set_password/',
            data={'new_password': 'AnotherStrong!2026'},
            content_type='application/json',
            **self._auth_headers(user, new_refresh),
        )
        self.assertEqual(replay.status_code, 400)

    def test_reauth_rejects_mismatched_google_account(self):
        user = User.objects.create_user(username='google_mismatch', password=None)
        SocialAccount.objects.create(user=user, provider='google', uid='expected-sub')
        client = self._browser()

        state, nonce = self._start_reauth(client, user)
        cb = self._finish_callback(client, state, nonce, subject='wrong-google-sub')
        self.assertEqual(cb.status_code, 302)
        self.assertEqual(cb['Location'], '/profile?google_reauth=mismatch#security')
        self.assertNotIn(REAUTH_VERIFIED_MARKER, client.session)

    def test_reauth_rejects_missing_or_stale_auth_time(self):
        user = User.objects.create_user(username='google_authtime', password=None)
        SocialAccount.objects.create(user=user, provider='google', uid='authtime-sub')

        for bad_auth_time in (None, 'not-a-number', int(time.time()) - 300, int(time.time()) + 120):
            caches['throttle'].clear()
            client = self._browser()
            state, nonce = self._start_reauth(client, user)
            cb = self._finish_callback(client, state, nonce, subject='authtime-sub', auth_time=bad_auth_time)
            self.assertEqual(cb.status_code, 302)
            self.assertEqual(cb['Location'], '/profile?google_reauth=expired#security')
            self.assertNotIn(REAUTH_VERIFIED_MARKER, client.session)

    def test_cross_user_reauth_session_reuse_is_rejected(self):
        user_a = User.objects.create_user(username='google_user_a', password=None)
        user_b = User.objects.create_user(username='google_user_b', password=None)
        SocialAccount.objects.create(user=user_a, provider='google', uid='sub-a')
        SocialAccount.objects.create(user=user_b, provider='google', uid='sub-b')

        client = self._browser()
        state, nonce = self._start_reauth(client, user_a)
        cb = self._finish_callback(client, state, nonce, subject='sub-a')
        self.assertEqual(cb['Location'], '/profile?google_reauth=verified#security')

        # User B tries to use User A's browser session with User B's JWT
        res = client.post(
            '/api/user/account/set_password/',
            data={'new_password': 'CrossUserStrong!2026'},
            content_type='application/json',
            **self._auth_headers(user_b),
        )
        self.assertEqual(res.status_code, 400)
        user_b.refresh_from_db()
        self.assertFalse(user_b.has_usable_password())

    def test_logout_clears_reauth_verified_marker(self):
        user = User.objects.create_user(username='google_logout_u', password=None)
        SocialAccount.objects.create(user=user, provider='google', uid='logout-sub')
        client = self._browser()

        state, nonce = self._start_reauth(client, user)
        cb = self._finish_callback(client, state, nonce, subject='logout-sub')
        self.assertEqual(cb['Location'], '/profile?google_reauth=verified#security')
        self.assertIn(REAUTH_VERIFIED_MARKER, client.session)

        logout_res = client.post('/api/user/account/logout/', **self._auth_headers(user))
        self.assertEqual(logout_res.status_code, 200)
        self.assertNotIn(REAUTH_VERIFIED_MARKER, client.session)
        self.assertNotIn(REAUTH_INTENT_MARKER, client.session)

    def test_user_with_existing_password_cannot_init_reauth(self):
        user = User.objects.create_user(username='has_pw_user', password='StrongPassword!2026')
        SocialAccount.objects.create(user=user, provider='google', uid='has-pw-sub')

        res = Client().post(
            '/api/user/account/google/reauth/init/',
            data={},
            content_type='application/json',
            **self._auth_headers(user),
        )
        self.assertEqual(res.status_code, 400)

    @override_settings(GOOGLE_LOGIN_ENABLED=False)
    def test_reauth_route_hidden_when_google_disabled(self):
        res = Client().post('/accounts/google/reauth/')
        self.assertEqual(res.status_code, 404)

    def test_missing_or_expired_reauth_returns_reauth_required_code(self):
        user = User.objects.create_user(username='google_expired_u', password=None)
        SocialAccount.objects.create(user=user, provider='google', uid='exp-sub')
        client = self._browser()

        # Missing marker
        res_missing = client.post(
            '/api/user/account/set_password/',
            data={'new_password': 'StrongPassword!2026'},
            content_type='application/json',
            **self._auth_headers(user),
        )
        self.assertEqual(res_missing.status_code, 400)
        self.assertEqual(res_missing.json()['code'], 'reauth_required')

        # Expired marker (> 300s)
        session = client.session
        session[REAUTH_VERIFIED_MARKER] = {
            'user_id': user.id,
            'sub': 'exp-sub',
            'purpose': 'set_password',
            'verified_at': time.time() - 600,
        }
        session.save()
        res_expired = client.post(
            '/api/user/account/set_password/',
            data={'new_password': 'StrongPassword!2026'},
            content_type='application/json',
            **self._auth_headers(user),
        )
        self.assertEqual(res_expired.status_code, 400)
        self.assertEqual(res_expired.json()['code'], 'reauth_required')

        # Unlinked SocialAccount between Re-Auth and set_password
        session = client.session
        session[REAUTH_VERIFIED_MARKER] = {
            'user_id': user.id,
            'sub': 'exp-sub',
            'purpose': 'set_password',
            'verified_at': time.time(),
        }
        session.save()
        SocialAccount.objects.filter(user=user, provider='google').delete()
        res_unlinked = client.post(
            '/api/user/account/set_password/',
            data={'new_password': 'StrongPassword!2026'},
            content_type='application/json',
            **self._auth_headers(user),
        )
        self.assertEqual(res_unlinked.status_code, 400)
        self.assertEqual(res_unlinked.json()['code'], 'reauth_required')

    def test_reauth_start_validation_and_callback_cancelled_redirect(self):
        user = User.objects.create_user(username='google_err_u', password=None)
        SocialAccount.objects.create(user=user, provider='google', uid='err-sub')
        client = self._browser()

        cfg = client.get('/api/user/account/google/config/').json()
        # Extra POST params rejected with 400
        bad_params = client.post(
            '/accounts/google/reauth/',
            {'csrfmiddlewaretoken': cfg['csrf_token'], 'reauth_token': 'x', 'extra': '1'},
        )
        self.assertEqual(bad_params.status_code, 400)

        # Cancelled callback redirects to /profile?google_reauth=cancelled#security
        state, _ = self._start_reauth(client, user)
        cb_cancelled = client.get('/accounts/google/login/callback/', {'state': state, 'error': 'access_denied'})
        self.assertEqual(cb_cancelled.status_code, 302)
        self.assertEqual(cb_cancelled['Location'], '/profile?google_reauth=cancelled#security')

    def test_delete_account_clears_auth_flow_session_markers(self):
        user = User.objects.create_user(username='del_marker_u', password=None)
        SocialAccount.objects.create(user=user, provider='google', uid='del-marker-sub')
        client = self._browser()
        session = client.session
        session[REAUTH_VERIFIED_MARKER] = {
            'user_id': user.id,
            'sub': 'del-marker-sub',
            'purpose': 'set_password',
            'verified_at': time.time(),
        }
        session.save()

        res = client.post(
            '/api/user/account/delete/',
            data={'username_confirmation': 'del_marker_u'},
            content_type='application/json',
            **self._auth_headers(user),
        )
        self.assertEqual(res.status_code, 200)
        self.assertNotIn(REAUTH_VERIFIED_MARKER, client.session)
