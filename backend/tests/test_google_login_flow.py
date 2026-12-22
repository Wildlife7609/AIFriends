import time
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

import jwt
from django.contrib.auth.models import User
from django.core.cache import caches
from django.test import Client, TestCase, override_settings
from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount

GOOGLE = {'google': {'APP': {'client_id': 'test-client', 'secret': 'test-secret', 'key': ''},
                     'SCOPE': ['openid', 'profile', 'email'], 'OAUTH_PKCE_ENABLED': True}}


@override_settings(GOOGLE_LOGIN_ENABLED=True, ALLOW_REGISTRATION=True, SOCIALACCOUNT_PROVIDERS=GOOGLE)
class GoogleLoginFlowTests(TestCase):
    def setUp(self):
        caches['throttle'].clear()
        self.client = Client()

    def _callback(self, subject='synthetic-sub', email='fixture@example.invalid', nonce_override=None):
        response = self.client.post('/accounts/google/login/')
        self.assertEqual(response.status_code, 302)
        state = parse_qs(urlsplit(response['Location']).query)['state'][0]
        nonce = self.client.session['socialaccount_states'][state][0]['aifriends_nonce']
        query = parse_qs(urlsplit(response['Location']).query)
        self.assertIn('openid', query['scope'][0].split())
        self.assertEqual(query['nonce'], [nonce])
        self.assertEqual(query['code_challenge_method'], ['S256'])
        now = int(time.time())
        token = jwt.encode({'iss': 'https://accounts.google.com', 'aud': 'test-client',
                            'sub': subject, 'email': email, 'email_verified': True, 'nonce': nonce if nonce_override is None else nonce_override,
                            'iat': now, 'exp': now + 300},
                           'synthetic-key-not-a-real-google-token-123456789', algorithm='HS256')
        with patch('allauth.socialaccount.providers.oauth2.client.OAuth2Client.get_access_token',
                   return_value={'access_token': 'synthetic', 'id_token': token, 'token_type': 'Bearer'}):
            return self.client.get('/accounts/google/login/callback/', {'state': state, 'code': 'synthetic'})

    def test_same_email_creates_separate_user_and_bridge_cleans_session(self):
        old = User.objects.create_user(username='olduser', email='fixture@example.invalid', password='old-password')
        EmailAddress.objects.create(user=old, email=old.email, verified=True, primary=True)
        response = self._callback()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/api/user/account/google/bridge/')
        linked = SocialAccount.objects.get(provider='google', uid='synthetic-sub')
        self.assertNotEqual(linked.user_id, old.pk)
        self.assertEqual(linked.user.email, old.email)
        self.assertEqual(EmailAddress.objects.filter(email=old.email).count(), 2)
        self.assertFalse(linked.user.has_usable_password())
        self.assertRegex(linked.user.username, r'^google_[a-z]{10}$')
        self.assertTrue(hasattr(linked.user, 'userprofile'))
        response = self.client.get(response['Location'])
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/auth/google/complete?new=1')
        self.assertTrue(response.cookies['refresh_token']['httponly'])
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(self.client.get('/api/user/account/google/bridge/').status_code, 403)
        self.assertEqual(self.client.post('/api/user/account/refresh_token/').status_code, 200)

    @override_settings(ALLOW_REGISTRATION=False)
    def test_registration_closed_and_existing_google_login_allowed(self):
        response = self._callback()
        self.assertEqual(response['Location'], '/login?error=signup_closed')
        self.assertFalse(SocialAccount.objects.exists())
        user = User.objects.create_user(username='existing', password='fixture')
        SocialAccount.objects.create(user=user, provider='google', uid='synthetic-sub')
        response = self._callback()
        self.assertEqual(response['Location'], '/api/user/account/google/bridge/')
        self.assertEqual(self.client.get(response['Location'])['Location'], '/auth/google/complete')

    def test_admin_session_alone_cannot_issue_jwt(self):
        admin = User.objects.create_superuser(username='admin', password='test-pass')
        self.client.force_login(admin)
        response = self.client.get('/api/user/account/google/bridge/')
        self.assertEqual(response.status_code, 403)
        self.assertNotIn('refresh_token', response.cookies)

    def test_bridge_failure_clears_session(self):
        self._callback()
        with patch('web.views.user.account.google.RefreshToken.for_user', side_effect=RuntimeError('injected')):
            self.client.raise_request_exception = False
            response = self.client.get('/api/user/account/google/bridge/')
        self.assertEqual(response.status_code, 500)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_unexpected_callback_failure_returns_fixed_error_and_clears_session(self):
        user = User.objects.create_user(username='pending')
        self.client.force_login(user)
        session = self.client.session
        session['aifriends_google_bridge'] = {'sub': 'fixture'}
        session.save()
        with patch('web.views.user.account.google.oauth2_callback', side_effect=RuntimeError('secret fixture')):
            response = self.client.get('/accounts/google/login/callback/')
        self.assertEqual(response['Location'], '/login?error=google_error')
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertNotIn('aifriends_google_bridge', self.client.session)

    def test_other_bridge_failures_clear_session(self):
        for target in ('web.views.user.account.google.HttpResponseRedirect', 'django.http.HttpResponse.set_cookie'):
            with self.subTest(target=target):
                self.client = Client()
                self._callback(subject='sub-' + target)
                self.client.raise_request_exception = False
                with patch(target, side_effect=RuntimeError('injected')):
                    response = self.client.get('/api/user/account/google/bridge/')
                self.assertEqual(response.status_code, 500)
                self.assertNotIn('_auth_user_id', self.client.session)

    def test_disabled_google_user_cannot_sign_in(self):
        user = User.objects.create_user(username='inactive', is_active=False)
        SocialAccount.objects.create(user=user, provider='google', uid='synthetic-sub')
        response = self._callback()
        self.assertEqual(response['Location'], '/login?error=google_error')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_invalid_nonce_does_not_create_user(self):
        response = self._callback(nonce_override='wrong-nonce')
        self.assertEqual(response['Location'], '/login?error=google_error')
        self.assertFalse(SocialAccount.objects.exists())
        self.assertFalse(User.objects.exists())

    def test_generated_username_collision_retries(self):
        User.objects.create_user(username='google_aaaaaaaaaa')
        with patch('web.services.google_auth._google_username', side_effect=['google_aaaaaaaaaa', 'google_bbbbbbbbbb']):
            response = self._callback()
        self.assertEqual(response['Location'], '/api/user/account/google/bridge/')
        self.assertTrue(User.objects.filter(username='google_bbbbbbbbbb').exists())

    def test_cancel_and_invalid_state_use_fixed_errors(self):
        from urllib.parse import parse_qs, urlsplit
        response = self.client.post('/accounts/google/login/')
        state = parse_qs(urlsplit(response['Location']).query)['state'][0]
        response = self.client.get('/accounts/google/login/callback/', {'state': state, 'error': 'access_denied'})
        self.assertEqual(response['Location'], '/login?error=google_cancelled')
        response = self.client.get('/accounts/google/login/callback/', {'state': state, 'code': 'unused'})
        self.assertEqual(response['Location'], '/login?error=google_state_invalid')

    def test_google_start_requires_csrf_and_rejects_connect(self):
        self.assertEqual(Client(enforce_csrf_checks=True).post('/accounts/google/login/').status_code, 403)
        self.assertEqual(self.client.post('/accounts/google/login/?process=connect').status_code, 400)

    def test_config_token_can_start_csrf_protected_login(self):
        client = Client(enforce_csrf_checks=True)
        response = client.get('/api/user/account/google/config/')
        self.assertTrue(response.data['enabled'])
        self.assertIn('csrftoken', response.cookies)
        started = client.post('/accounts/google/login/', {'csrfmiddlewaretoken': response.data['csrf_token']})
        self.assertEqual(started.status_code, 302)

    def test_google_start_is_rate_limited(self):
        for _ in range(5):
            self.assertEqual(self.client.post('/accounts/google/login/').status_code, 302)
        self.assertEqual(self.client.post('/accounts/google/login/').status_code, 429)

    def test_unneeded_allauth_routes_are_not_exposed(self):
        for path in ('/accounts/login/', '/accounts/logout/', '/accounts/email/',
                     '/accounts/google/login/token/'):
            self.assertEqual(self.client.get(path).status_code, 404)
        self.client.force_login(User.objects.create_user(username='signed-in'))
        self.assertEqual(self.client.get('/accounts/email/').status_code, 404)
