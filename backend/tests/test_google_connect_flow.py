import time
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

import jwt
from django.contrib.auth.models import User
from django.core.cache import caches
from django.test import Client, TestCase, override_settings
from rest_framework_simplejwt.tokens import RefreshToken
from allauth.socialaccount.models import SocialAccount

from web.services.google_auth import CONNECT_INTENT_MARKER

GOOGLE = {
    'google': {
        'APP': {'client_id': 'test-client', 'secret': 'test-secret', 'key': ''},
        'SCOPE': ['openid', 'profile', 'email'],
        'OAUTH_PKCE_ENABLED': True,
    }
}


@override_settings(GOOGLE_LOGIN_ENABLED=True, ALLOW_REGISTRATION=True, SOCIALACCOUNT_PROVIDERS=GOOGLE)
class GoogleConnectFlowTests(TestCase):
    def setUp(self):
        caches['throttle'].clear()

    def _browser(self):
        return Client(enforce_csrf_checks=True)

    def _auth_headers(self, user):
        token = str(RefreshToken.for_user(user).access_token)
        return {'HTTP_AUTHORIZATION': f'Bearer {token}'}

    def _start_connect(self, client, user, password):
        init_res = client.post(
            '/api/user/account/google/connect/init/',
            data={'password': password},
            content_type='application/json',
            **self._auth_headers(user),
        )
        self.assertEqual(init_res.status_code, 200)
        payload = init_res.json()['data']
        start_res = client.post(
            '/accounts/google/connect/',
            {
                'csrfmiddlewaretoken': payload['csrf_token'],
                'connect_token': payload['connect_token'],
            },
        )
        self.assertEqual(start_res.status_code, 302)
        query = parse_qs(urlsplit(start_res['Location']).query)
        state = query['state'][0]
        nonce = client.session['socialaccount_states'][state][0]['aifriends_nonce']
        self.assertEqual(query['nonce'], [nonce])
        self.assertEqual(query['prompt'], ['select_account'])
        self.assertEqual(query['code_challenge_method'], ['S256'])
        return state, nonce

    def _assert_google_login(self, expected_user, subject, email):
        login_client = self._browser()
        cfg = login_client.get('/api/user/account/google/config/').json()
        start_login = login_client.post('/accounts/google/login/', {'csrfmiddlewaretoken': cfg['csrf_token']})
        self.assertEqual(start_login.status_code, 302)
        login_state = parse_qs(urlsplit(start_login['Location']).query)['state'][0]
        login_nonce = login_client.session['socialaccount_states'][login_state][0]['aifriends_nonce']
        login_cb = self._finish_callback(login_client, login_state, login_nonce, subject=subject, email=email)
        self.assertEqual(login_cb['Location'], '/api/user/account/google/bridge/')
        bridge = login_client.get(login_cb['Location'])
        self.assertEqual(bridge['Location'], '/auth/google/complete')
        cookie = bridge.cookies['refresh_token']
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Lax')
        self.assertEqual(str(RefreshToken(cookie.value)['user_id']), str(expected_user.id))

    def _finish_callback(self, client, state, nonce, subject='connect-sub', email='linked@example.invalid', **claims):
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

    def test_existing_user_connects_google_without_mutating_profile_and_can_sign_in(self):
        user = User.objects.create_user(
            username='alice', email='orig@example.invalid', password='StrongPassword123!'
        )
        user.userprofile.profile = 'Original bio'
        user.userprofile.save()

        client = self._browser()
        # Wrong password rejected
        bad = client.post(
            '/api/user/account/google/connect/init/',
            data={'password': 'wrong-password'},
            content_type='application/json',
            **self._auth_headers(user),
        )
        self.assertEqual(bad.status_code, 400)
        self.assertNotIn(CONNECT_INTENT_MARKER, client.session)

        state, nonce = self._start_connect(client, user, 'StrongPassword123!')
        # Callback runs with anonymous Django session (no _auth_user_id)
        self.assertNotIn('_auth_user_id', client.session)
        res = self._finish_callback(client, state, nonce, subject='alice-google-sub', email='alice.g@example.invalid')
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res['Location'], '/profile?google_connect=success#security')
        self.assertTrue(SocialAccount.objects.filter(user=user, provider='google', uid='alice-google-sub').exists())
        self.assertNotIn('_auth_user_id', client.session)
        self.assertNotIn('refresh_token', res.cookies)

        # Profile fields are untouched
        user.refresh_from_db()
        user.userprofile.refresh_from_db()
        self.assertEqual(user.username, 'alice')
        self.assertEqual(user.email, 'orig@example.invalid')
        self.assertEqual(user.userprofile.profile, 'Original bio')

        # get_user_info reflects the newly connected Google method
        info_res = client.get('/api/user/account/get_user_info/', **self._auth_headers(user))
        self.assertEqual(info_res.status_code, 200)
        self.assertEqual(
            info_res.json()['data']['auth_methods'],
            {
                'password': True,
                'google': {
                    'enabled': True,
                    'connected': True,
                    'email': 'alice.g@example.invalid',
                },
            },
        )

        # Subsequent Google login signs into `alice` rather than creating a new user
        self._assert_google_login(user, subject='alice-google-sub', email='alice.g@example.invalid')
        self.assertEqual(User.objects.count(), 1)

    def test_superuser_follows_same_connect_and_google_login_flow(self):
        admin = User.objects.create_superuser(username='root_admin', email='', password='AdminPassword123!')
        client = self._browser()
        state, nonce = self._start_connect(client, admin, 'AdminPassword123!')
        res = self._finish_callback(client, state, nonce, subject='admin-sub', email='admin@example.invalid')
        self.assertEqual(res['Location'], '/profile?google_connect=success#security')
        self.assertTrue(SocialAccount.objects.filter(user=admin, provider='google', uid='admin-sub').exists())

        self._assert_google_login(admin, subject='admin-sub', email='admin@example.invalid')
        self.assertEqual(User.objects.count(), 1)

    @override_settings(ALLOW_REGISTRATION=False)
    def test_connect_is_allowed_when_registration_is_closed(self):
        user = User.objects.create_user(username='existing_user', password='StrongPassword123!')
        client = self._browser()
        state, nonce = self._start_connect(client, user, 'StrongPassword123!')
        res = self._finish_callback(client, state, nonce, subject='closed-reg-sub')
        self.assertEqual(res['Location'], '/profile?google_connect=success#security')
        self.assertTrue(SocialAccount.objects.filter(user=user, provider='google', uid='closed-reg-sub').exists())

    def test_conflict_already_linked_to_another_user_is_rejected(self):
        user_a = User.objects.create_user(username='user_a', password='StrongPassword123!')
        user_b = User.objects.create_user(username='user_b', password='StrongPassword123!')
        SocialAccount.objects.create(user=user_b, provider='google', uid='taken-sub')

        client = self._browser()
        state, nonce = self._start_connect(client, user_a, 'StrongPassword123!')
        res = self._finish_callback(client, state, nonce, subject='taken-sub')
        self.assertEqual(res['Location'], '/profile?google_connect=already_linked#security')
        self.assertFalse(SocialAccount.objects.filter(user=user_a, provider='google').exists())
        self.assertEqual(SocialAccount.objects.get(provider='google', uid='taken-sub').user_id, user_b.id)

    def test_connect_race_integrity_error_recovers_via_savepoint(self):
        user_a = User.objects.create_user(username='race_a', password='StrongPassword123!')
        user_b = User.objects.create_user(username='race_b', password='StrongPassword123!')
        SocialAccount.objects.create(user=user_b, provider='google', uid='race-sub')

        client = self._browser()
        state, nonce = self._start_connect(client, user_a, 'StrongPassword123!')

        # Simulate T2 race: pre-check misses `race-sub`, so save() hits a real DB IntegrityError.
        real_filter = SocialAccount.objects.filter
        skipped_precheck = {'done': False}

        def racy_filter(*args, **kwargs):
            if not skipped_precheck['done'] and kwargs == {'provider': 'google', 'uid': 'race-sub'}:
                skipped_precheck['done'] = True
                return real_filter(pk__in=[])
            return real_filter(*args, **kwargs)

        with patch.object(SocialAccount.objects, 'filter', side_effect=racy_filter):
            res = self._finish_callback(client, state, nonce, subject='race-sub')

        self.assertEqual(res['Location'], '/profile?google_connect=already_linked#security')
        self.assertFalse(SocialAccount.objects.filter(user=user_a, provider='google').exists())
        self.assertEqual(SocialAccount.objects.get(provider='google', uid='race-sub').user_id, user_b.id)

    def test_second_google_account_is_rejected_after_first_connect(self):
        user = User.objects.create_user(username='dual_tab', password='StrongPassword123!')
        client = self._browser()
        state1, nonce1 = self._start_connect(client, user, 'StrongPassword123!')
        state2, nonce2 = self._start_connect(client, user, 'StrongPassword123!')

        res1 = self._finish_callback(client, state1, nonce1, subject='first-google-sub', email='one@example.invalid')
        self.assertEqual(res1['Location'], '/profile?google_connect=success#security')

        res2 = self._finish_callback(client, state2, nonce2, subject='second-google-sub', email='two@example.invalid')
        self.assertEqual(res2['Location'], '/profile?google_connect=already_has_google#security')
        self.assertEqual(SocialAccount.objects.filter(user=user, provider='google').count(), 1)
        self.assertTrue(SocialAccount.objects.filter(user=user, provider='google', uid='first-google-sub').exists())

        # Replaying with the same Google sub returns already_connected
        state3, nonce3 = self._start_connect_bypass_init_check(client, user)
        res3 = self._finish_callback(client, state3, nonce3, subject='first-google-sub')
        self.assertEqual(res3['Location'], '/profile?google_connect=already_connected#security')

    def _start_connect_bypass_init_check(self, client, user):
        """Bypass connect/init pre-checks to test defense-in-depth at the callback layer."""
        session = client.session
        session[CONNECT_INTENT_MARKER] = {
            'user_id': user.id,
            'pw_hash': user.get_session_auth_hash(),
            'token': 'tok-123',
            'issued_at': time.time(),
        }
        session.save()
        start_res = client.post(
            '/accounts/google/connect/',
            {'csrfmiddlewaretoken': client.cookies['csrftoken'].value, 'connect_token': 'tok-123'},
        )
        state = parse_qs(urlsplit(start_res['Location']).query)['state'][0]
        nonce = client.session['socialaccount_states'][state][0]['aifriends_nonce']
        return state, nonce

    def test_callback_rejects_missing_state_user_id_and_invalid_nonce(self):
        user = User.objects.create_user(username='tamper_user', password='StrongPassword123!')
        client = self._browser()
        state, nonce = self._start_connect(client, user, 'StrongPassword123!')

        # Remove aifriends_user_id from server-side state
        session = client.session
        session['socialaccount_states'][state][0].pop('aifriends_user_id', None)
        session.save()
        res = self._finish_callback(client, state, nonce, subject='tamper-sub')
        self.assertEqual(res['Location'], '/profile?google_connect=error#security')
        self.assertFalse(SocialAccount.objects.exists())

        # Invalid nonce redirects to /profile?google_connect=error#security
        state2, _ = self._start_connect(client, user, 'StrongPassword123!')
        res2 = self._finish_callback(client, state2, 'wrong-nonce', subject='tamper-sub-2')
        self.assertEqual(res2['Location'], '/profile?google_connect=error#security')
        self.assertFalse(SocialAccount.objects.exists())

    def test_connect_cancel_and_expired_redirect_to_profile(self):
        user = User.objects.create_user(username='cancel_user', password='StrongPassword123!')
        client = self._browser()
        state, _ = self._start_connect(client, user, 'StrongPassword123!')

        cancel_res = client.get('/accounts/google/login/callback/', {'state': state, 'error': 'access_denied'})
        self.assertEqual(cancel_res['Location'], '/profile?google_connect=cancelled#security')

        # State expired in allauth before callback -> /profile?google_connect=expired#security
        state2, _ = self._start_connect(client, user, 'StrongPassword123!')
        session = client.session
        session['socialaccount_states'].pop(state2, None)
        session.save()
        expired_res = client.get('/accounts/google/login/callback/', {'state': state2, 'code': 'unused'})
        self.assertEqual(expired_res['Location'], '/profile?google_connect=expired#security')

        # Real callback replay after a completed connect is rejected before token exchange
        state3, nonce3 = self._start_connect(client, user, 'StrongPassword123!')
        first_cb = self._finish_callback(client, state3, nonce3, subject='real-replay-sub')
        self.assertEqual(first_cb['Location'], '/profile?google_connect=success#security')
        with patch('allauth.socialaccount.providers.oauth2.client.OAuth2Client.get_access_token') as mock_token:
            replay_cb = client.get('/accounts/google/login/callback/', {'state': state3, 'code': 'synthetic'})
        mock_token.assert_not_called()
        self.assertEqual(replay_cb.status_code, 302)
        self.assertEqual(replay_cb['Location'], '/login?error=google_state_invalid')
        self.assertEqual(SocialAccount.objects.filter(user=user, provider='google').count(), 1)

        # Expired connect_token (> 120s)
        session = client.session
        session[CONNECT_INTENT_MARKER] = {'user_id': user.id, 'token': 'old-tok', 'issued_at': time.time() - 200}
        session.save()
        expired_start = client.post(
            '/accounts/google/connect/',
            {'csrfmiddlewaretoken': client.cookies['csrftoken'].value, 'connect_token': 'old-tok'},
        )
        self.assertEqual(expired_start['Location'], '/profile?google_connect=expired#security')

    def test_connect_init_rate_limit_is_per_user(self):
        user_a = User.objects.create_user(username='rl_a', password='StrongPassword123!')
        user_b = User.objects.create_user(username='rl_b', password='StrongPassword123!')
        client = Client()

        for i in range(5):
            res = client.post(
                '/api/user/account/google/connect/init/',
                data={'password': 'wrong'},
                content_type='application/json',
                HTTP_CF_CONNECTING_IP=f'198.51.100.{i + 1}',
                **self._auth_headers(user_a),
            )
            self.assertEqual(res.status_code, 400)

        # 6th attempt by user_a from yet another IP is still throttled (per-user!)
        throttled = client.post(
            '/api/user/account/google/connect/init/',
            data={'password': 'StrongPassword123!'},
            content_type='application/json',
            HTTP_CF_CONNECTING_IP='198.51.100.99',
            **self._auth_headers(user_a),
        )
        self.assertEqual(throttled.status_code, 429)
        self.assertEqual(throttled.json()['code'], 'throttled')

        # user_b from the exact same IP is NOT blocked by user_a's throttle
        ok_b = client.post(
            '/api/user/account/google/connect/init/',
            data={'password': 'StrongPassword123!'},
            content_type='application/json',
            HTTP_CF_CONNECTING_IP='198.51.100.99',
            **self._auth_headers(user_b),
        )
        self.assertEqual(ok_b.status_code, 200)

    @override_settings(GOOGLE_LOGIN_ENABLED=False)
    def test_connect_and_login_routes_blocked_when_google_disabled(self):
        user = User.objects.create_user(username='disabled_g', password='StrongPassword123!')
        client = Client()
        self.assertEqual(client.post('/accounts/google/connect/').status_code, 404)
        self.assertEqual(client.post('/accounts/google/login/').status_code, 404)
        self.assertEqual(client.get('/accounts/google/login/callback/').status_code, 404)
        init_res = client.post(
            '/api/user/account/google/connect/init/',
            data={'password': 'StrongPassword123!'},
            content_type='application/json',
            **self._auth_headers(user),
        )
        self.assertEqual(init_res.status_code, 400)

    def test_callback_rejects_bad_id_token_claims(self):
        user = User.objects.create_user(username='claims_user', password='StrongPassword123!')
        cases = {
            'aud': {'aud': 'other-client'},
            'iss': {'iss': 'https://evil.example'},
            'expired': {'exp': int(time.time()) - 3600},
        }
        for name, override in cases.items():
            with self.subTest(claim=name):
                client = self._browser()
                state, nonce = self._start_connect(client, user, 'StrongPassword123!')
                res = self._finish_callback(client, state, nonce, subject=f'bad-{name}', **override)
                self.assertEqual(res.status_code, 302)
                self.assertEqual(res['Location'], '/profile?google_connect=error#security')
                self.assertFalse(SocialAccount.objects.filter(user=user).exists())

    def test_callback_with_unverified_email_still_links_by_sub(self):
        # Connect identifies accounts strictly by `sub` (email is display-only and never auto-links).
        user = User.objects.create_user(username='unverified_email_user', password='StrongPassword123!')
        client = self._browser()
        state, nonce = self._start_connect(client, user, 'StrongPassword123!')
        res = self._finish_callback(
            client, state, nonce, subject='unverified-sub', email='unverified@example.invalid', email_verified=False
        )
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res['Location'], '/profile?google_connect=success#security')
        self.assertTrue(SocialAccount.objects.filter(user=user, provider='google', uid='unverified-sub').exists())

    def test_callback_rejects_user_deactivated_or_deleted_mid_flow(self):
        for action in ('deactivate', 'delete'):
            with self.subTest(action=action):
                user = User.objects.create_user(username=f'mid_{action}', password='StrongPassword123!')
                client = self._browser()
                state, nonce = self._start_connect(client, user, 'StrongPassword123!')
                if action == 'deactivate':
                    user.is_active = False
                    user.save(update_fields=['is_active'])
                else:
                    user.delete()
                res = self._finish_callback(client, state, nonce, subject=f'mid-{action}-sub')
                self.assertEqual(res.status_code, 302)
                self.assertEqual(res['Location'], '/profile?google_connect=error#security')
                self.assertFalse(SocialAccount.objects.filter(uid=f'mid-{action}-sub').exists())

    def test_password_change_on_another_device_invalidates_pending_connect(self):
        user = User.objects.create_user(username='pw_change_mid', password='StrongPassword123!')
        browser_a = self._browser()
        state, nonce = self._start_connect(browser_a, user, 'StrongPassword123!')

        # User changes password from another device (different browser/session)
        other_device = self._browser()
        chg = other_device.post(
            '/api/user/account/change_password/',
            data={'old_password': 'StrongPassword123!', 'new_password': 'NewStrongPassword456!'},
            content_type='application/json',
            **self._auth_headers(user),
        )
        self.assertEqual(chg.status_code, 200)

        # Completing the old callback in browser_a must fail as expired
        res = self._finish_callback(browser_a, state, nonce, subject='stale-pw-sub')
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res['Location'], '/profile?google_connect=expired#security')
        self.assertFalse(SocialAccount.objects.filter(user=user).exists())

    def test_logout_invalidates_pending_connect_in_same_browser(self):
        user = User.objects.create_user(username='logout_mid', password='StrongPassword123!')
        browser = self._browser()
        state, nonce = self._start_connect(browser, user, 'StrongPassword123!')

        # User logs out in another tab of the same browser
        logout_res = browser.post('/api/user/account/logout/', **self._auth_headers(user))
        self.assertEqual(logout_res.status_code, 200)
        self.assertNotIn('socialaccount_states', browser.session)

        # Returning to the Google callback tab can no longer complete the binding
        with patch('allauth.socialaccount.providers.oauth2.client.OAuth2Client.get_access_token') as mock_token:
            res = browser.get('/accounts/google/login/callback/', {'state': state, 'code': 'synthetic'})
        mock_token.assert_not_called()
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res['Location'], '/login?error=google_state_invalid')
        self.assertFalse(SocialAccount.objects.filter(user=user).exists())

    def test_callback_from_another_browser_is_rejected(self):
        user_a = User.objects.create_user(username='cross_browser_a', password='StrongPassword123!')
        user_b = User.objects.create_user(username='cross_browser_b', password='StrongPassword123!')

        # 1) Fresh anonymous browser tries to complete user_a's callback
        state_a, nonce_a = self._start_connect(self._browser(), user_a, 'StrongPassword123!')
        res = self._finish_callback(self._browser(), state_a, nonce_a, subject='victim-sub')
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res['Location'], '/login?error=google_state_invalid')
        self.assertFalse(SocialAccount.objects.exists())

        # 2) Cross-user mix-up: victim browser (with its own active connect flow) opens attacker's callback URL
        victim_client = self._browser()
        self._start_connect(victim_client, user_b, 'StrongPassword123!')
        mixup_res = self._finish_callback(victim_client, state_a, nonce_a, subject='attacker-sub')
        self.assertEqual(mixup_res.status_code, 302)
        self.assertEqual(mixup_res['Location'], '/login?error=google_state_invalid')
        self.assertFalse(SocialAccount.objects.exists())

    def test_connect_provider_errors_redirect_without_500(self):
        user = User.objects.create_user(username='provider_err_user', password='StrongPassword123!')
        client = self._browser()

        # Token endpoint raises an unexpected exception -> redirects to error (no 500)
        state1, _ = self._start_connect(client, user, 'StrongPassword123!')
        with patch(
            'allauth.socialaccount.providers.oauth2.client.OAuth2Client.get_access_token',
            side_effect=RuntimeError('upstream timeout'),
        ):
            res1 = client.get('/accounts/google/login/callback/', {'state': state1, 'code': 'synthetic'})
        self.assertEqual(res1.status_code, 302)
        self.assertEqual(res1['Location'], '/profile?google_connect=error#security')
        self.assertFalse(SocialAccount.objects.exists())

        # Provider returns non-cancel error (e.g. server_error) -> redirects to error
        state2, _ = self._start_connect(client, user, 'StrongPassword123!')
        res2 = client.get('/accounts/google/login/callback/', {'state': state2, 'error': 'server_error'})
        self.assertEqual(res2.status_code, 302)
        self.assertEqual(res2['Location'], '/profile?google_connect=error#security')
        self.assertFalse(SocialAccount.objects.exists())

    def test_connect_start_enforces_csrf_and_one_time_connect_token(self):
        user = User.objects.create_user(username='csrf_tok_user', password='StrongPassword123!')

        # Missing CSRF token is rejected with 403
        csrf_client = self._browser()
        init_res = csrf_client.post(
            '/api/user/account/google/connect/init/',
            data={'password': 'StrongPassword123!'},
            content_type='application/json',
            **self._auth_headers(user),
        )
        self.assertEqual(init_res.status_code, 200)
        payload = init_res.json()['data']
        no_csrf = csrf_client.post('/accounts/google/connect/', {'connect_token': payload['connect_token']})
        self.assertEqual(no_csrf.status_code, 403)

        # Mismatched (including non-ASCII) connect_token is rejected without 500 and consumes the marker
        wrong_tok = csrf_client.post(
            '/accounts/google/connect/',
            {'csrfmiddlewaretoken': payload['csrf_token'], 'connect_token': '你好-wrong-token'},
        )
        self.assertEqual(wrong_tok.status_code, 302)
        self.assertEqual(wrong_tok['Location'], '/profile?google_connect=expired#security')

        # After a failed guess, the original valid connect_token is also invalidated
        retry = csrf_client.post(
            '/accounts/google/connect/',
            {'csrfmiddlewaretoken': payload['csrf_token'], 'connect_token': payload['connect_token']},
        )
        self.assertEqual(retry.status_code, 302)
        self.assertEqual(retry['Location'], '/profile?google_connect=expired#security')

        # Replaying a valid connect_token a second time is rejected
        init_res2 = csrf_client.post(
            '/api/user/account/google/connect/init/',
            data={'password': 'StrongPassword123!'},
            content_type='application/json',
            **self._auth_headers(user),
        )
        payload2 = init_res2.json()['data']
        first_use = csrf_client.post(
            '/accounts/google/connect/',
            {'csrfmiddlewaretoken': payload2['csrf_token'], 'connect_token': payload2['connect_token']},
        )
        self.assertEqual(first_use.status_code, 302)
        self.assertIn('accounts.google.com', first_use['Location'])

        replay = csrf_client.post(
            '/accounts/google/connect/',
            {'csrfmiddlewaretoken': payload2['csrf_token'], 'connect_token': payload2['connect_token']},
        )
        self.assertEqual(replay.status_code, 302)
        self.assertEqual(replay['Location'], '/profile?google_connect=expired#security')

    def test_connect_init_guards_unauthenticated_unusable_password_and_already_connected(self):
        client = Client()

        # Unauthenticated -> 401
        unauth = client.post(
            '/api/user/account/google/connect/init/',
            data={'password': 'StrongPassword123!'},
            content_type='application/json',
        )
        self.assertEqual(unauth.status_code, 401)

        # User without usable password -> 400 (no connect marker issued)
        no_pw_user = User.objects.create_user(username='no_pw_init', password=None)
        no_pw_res = client.post(
            '/api/user/account/google/connect/init/',
            data={'password': ''},
            content_type='application/json',
            **self._auth_headers(no_pw_user),
        )
        self.assertEqual(no_pw_res.status_code, 400)
        self.assertNotIn('result', no_pw_res.json())
        self.assertIn('msg', no_pw_res.json())
        self.assertNotIn(CONNECT_INTENT_MARKER, client.session)

        # User who already has Google connected -> rejected at init (400, no connect marker issued)
        linked_user = User.objects.create_user(username='already_g_init', password='StrongPassword123!')
        SocialAccount.objects.create(user=linked_user, provider='google', uid='existing-init-sub')
        dup_res = client.post(
            '/api/user/account/google/connect/init/',
            data={'password': 'StrongPassword123!'},
            content_type='application/json',
            **self._auth_headers(linked_user),
        )
        self.assertEqual(dup_res.status_code, 400)
        self.assertNotIn('result', dup_res.json())
        self.assertIn('msg', dup_res.json())
        self.assertNotIn(CONNECT_INTENT_MARKER, client.session)
