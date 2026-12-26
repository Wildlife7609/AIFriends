from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken
from allauth.socialaccount.models import SocialAccount

from web.models.character import Character
from web.services.auth_methods import (
    can_disconnect_provider,
    count_usable_auth_methods,
    get_auth_methods,
    is_provider_enabled,
)


class AuthMethodsServiceTests(TestCase):
    def _make_user(self, username, password='fixture-password-123', google_uid=None, google_email=None):
        user = User.objects.create_user(username=username, password=password)
        if google_uid is not None:
            extra_data = {'email': google_email} if google_email is not None else {}
            SocialAccount.objects.create(user=user, provider='google', uid=google_uid, extra_data=extra_data)
        return user

    def _auth_client(self, user):
        client = APIClient()
        token = str(RefreshToken.for_user(user).access_token)
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        return client

    def _expected_methods(self, *, password, enabled, connected, email=None):
        return {
            'password': password,
            'google': {'enabled': enabled, 'connected': connected, 'email': email},
        }

    # ── Core states ──────────────────────────────────────────────────────────

    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_password_only_user(self):
        user = self._make_user('pw_only')
        self.assertEqual(get_auth_methods(user), self._expected_methods(password=True, enabled=True, connected=False))
        self.assertEqual(count_usable_auth_methods(user), 1)
        self.assertTrue(can_disconnect_provider(user, 'google'))

    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_google_only_user(self):
        user = self._make_user('google_only', password=None, google_uid='sub-google-only', google_email='solo@example.invalid')
        self.assertEqual(
            get_auth_methods(user),
            self._expected_methods(password=False, enabled=True, connected=True, email='solo@example.invalid'),
        )
        self.assertEqual(count_usable_auth_methods(user), 1)
        self.assertFalse(can_disconnect_provider(user, 'google'))

    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_password_and_google_user(self):
        user = self._make_user('both_user', google_uid='sub-both', google_email='both@example.invalid')
        self.assertEqual(
            get_auth_methods(user),
            self._expected_methods(password=True, enabled=True, connected=True, email='both@example.invalid'),
        )
        self.assertEqual(count_usable_auth_methods(user), 2)
        self.assertTrue(can_disconnect_provider(user, 'google'))

    # ── GOOGLE_LOGIN_ENABLED=False policy ────────────────────────────────────

    @override_settings(GOOGLE_LOGIN_ENABLED=False)
    def test_google_disabled_allows_disconnect_when_password_exists(self):
        both = self._make_user('disabled_both', google_uid='sub-disabled-both', google_email='both-off@example.invalid')
        self.assertEqual(
            get_auth_methods(both),
            self._expected_methods(password=True, enabled=False, connected=True, email='both-off@example.invalid'),
        )
        self.assertEqual(count_usable_auth_methods(both), 1)
        self.assertTrue(can_disconnect_provider(both, 'google'))

    @override_settings(GOOGLE_LOGIN_ENABLED=False)
    def test_google_disabled_blocks_disconnect_for_google_only_user(self):
        solo = self._make_user('disabled_solo', password=None, google_uid='sub-disabled-solo', google_email='solo-off@example.invalid')
        self.assertEqual(
            get_auth_methods(solo),
            self._expected_methods(password=False, enabled=False, connected=True, email='solo-off@example.invalid'),
        )
        self.assertEqual(count_usable_auth_methods(solo), 0)
        self.assertFalse(can_disconnect_provider(solo, 'google'))

    # ── API payloads & privacy boundaries ────────────────────────────────────

    def test_user_profile_to_dict_omits_private_auth_fields(self):
        user = self._make_user('self_user', google_uid='sub-self', google_email='private@example.invalid')
        profile_dict = user.userprofile.to_dict()
        self.assertNotIn('email', profile_dict)
        self.assertNotIn('auth_methods', profile_dict)

    def test_get_user_info_requires_authentication(self):
        self.assertEqual(APIClient().get('/api/user/account/get_user_info/').status_code, 401)

    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_get_user_info_returns_own_auth_methods(self):
        user = self._make_user('self_user', google_uid='sub-self', google_email='private@example.invalid')
        response = self._auth_client(user).get('/api/user/account/get_user_info/')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('result', response.data)
        data = response.data['data']
        self.assertEqual(data['has_usable_password'], data['auth_methods']['password'])
        self.assertEqual(
            data['auth_methods'],
            self._expected_methods(password=True, enabled=True, connected=True, email='private@example.invalid'),
        )

    @override_settings(GOOGLE_LOGIN_ENABLED=True, ALLOW_REGISTRATION=True)
    def test_register_includes_auth_methods(self):
        res = APIClient().post(
            '/api/user/account/register/',
            {'username': 'new_reg_user', 'password': 'fixture-password-123'},
            format='json',
        )
        self.assertEqual(res.status_code, 200)
        data = res.data['data']
        self.assertEqual(data['has_usable_password'], data['auth_methods']['password'])
        self.assertEqual(
            data['auth_methods'],
            self._expected_methods(password=True, enabled=True, connected=False),
        )

    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_login_includes_auth_methods(self):
        self._make_user('login_user', password='fixture-password-123')
        res = APIClient().post(
            '/api/user/account/login/',
            {'username': 'login_user', 'password': 'fixture-password-123'},
            format='json',
        )
        self.assertEqual(res.status_code, 200)
        data = res.data['data']
        self.assertEqual(data['has_usable_password'], data['auth_methods']['password'])
        self.assertEqual(
            data['auth_methods'],
            self._expected_methods(password=True, enabled=True, connected=False),
        )

    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_other_user_space_page_hides_google_email_and_auth_methods(self):
        owner = self._make_user('owner_a', google_uid='sub-owner-a', google_email='secret-owner-a@example.invalid')
        Character.objects.create(author=owner.userprofile, name='Owner Bot', profile='Bio', is_public=True)
        client_b = self._auth_client(self._make_user('viewer_b'))

        res = client_b.get('/api/create/character/get_list/', {'user_id': owner.id})
        self.assertEqual(res.status_code, 200)
        body = res.content.decode('utf-8')
        self.assertIn('Owner Bot', body)
        self.assertNotIn('secret-owner-a@example.invalid', body)
        self.assertNotIn('auth_methods', body)

    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_public_homepage_hides_google_email_and_auth_methods(self):
        owner = self._make_user('owner_home', google_uid='sub-owner-home', google_email='secret-home@example.invalid')
        Character.objects.create(author=owner.userprofile, name='Public Bot', profile='Bio', is_public=True)
        client_b = self._auth_client(self._make_user('viewer_home'))

        res = client_b.get('/api/homepage/index/')
        self.assertEqual(res.status_code, 200)
        body = res.content.decode('utf-8')
        self.assertIn('Public Bot', body)
        self.assertNotIn('secret-home@example.invalid', body)
        self.assertNotIn('auth_methods', body)

    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_get_user_info_is_scoped_to_authenticated_user(self):
        self._make_user('owner_scoped', google_uid='sub-scoped', google_email='secret-scoped@example.invalid')
        viewer = self._make_user(
            'viewer_scoped', google_uid='sub-viewer-scoped', google_email='viewer-scoped@example.invalid'
        )
        client_b = self._auth_client(viewer)

        res = client_b.get('/api/user/account/get_user_info/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['data']['username'], 'viewer_scoped')
        self.assertNotIn('secret-scoped@example.invalid', res.content.decode('utf-8'))
        self.assertEqual(
            res.data['data']['auth_methods'],
            self._expected_methods(password=True, enabled=True, connected=True, email='viewer-scoped@example.invalid'),
        )

    # ── Edge cases ───────────────────────────────────────────────────────────

    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_no_password_and_no_google(self):
        orphan = self._make_user('no_methods', password=None)
        self.assertEqual(
            get_auth_methods(orphan),
            self._expected_methods(password=False, enabled=True, connected=False, email=None),
        )
        self.assertEqual(count_usable_auth_methods(orphan), 0)
        self.assertFalse(can_disconnect_provider(orphan, 'google'))

    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_blank_password_is_not_a_usable_method(self):
        user = User.objects.create(username='blank_pw')  # password == ''
        SocialAccount.objects.create(
            user=user, provider='google', uid='sub-blank-pw', extra_data={'email': 'blank@example.invalid'}
        )
        self.assertEqual(user.password, '')
        self.assertEqual(
            get_auth_methods(user),
            self._expected_methods(password=False, enabled=True, connected=True, email='blank@example.invalid'),
        )
        self.assertEqual(count_usable_auth_methods(user), 1)
        self.assertFalse(can_disconnect_provider(user, 'google'))

    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_malformed_extra_data_email_is_sanitized(self):
        for idx, (extra, expected_email) in enumerate((
            ({}, None),
            ({'email': ''}, None),
            ({'email': '   '}, None),
            ({'email': 12345}, None),
            ({'email': None}, None),
            ({'email': '  trimmed@example.invalid  '}, 'trimmed@example.invalid'),
        )):
            with self.subTest(extra=extra):
                user = self._make_user(f'extra_{idx}')
                SocialAccount.objects.create(user=user, provider='google', uid=f'sub-extra-{idx}', extra_data=extra)
                self.assertEqual(get_auth_methods(user)['google']['email'], expected_email)

    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_duplicate_google_accounts_still_count_as_single_method(self):
        user = self._make_user('dup_google', password=None, google_uid='sub-first', google_email='first@example.invalid')
        SocialAccount.objects.create(
            user=user, provider='google', uid='sub-second', extra_data={'email': 'second@example.invalid'}
        )
        self.assertEqual(get_auth_methods(user)['google']['email'], 'first@example.invalid')
        self.assertEqual(count_usable_auth_methods(user), 1)
        self.assertFalse(can_disconnect_provider(user, 'google'))

    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_unknown_provider_does_not_count_as_usable_method(self):
        github_only = self._make_user('github_only', password=None)
        SocialAccount.objects.create(user=github_only, provider='github', uid='gh-only', extra_data={})
        self.assertFalse(is_provider_enabled('github'))
        self.assertEqual(count_usable_auth_methods(github_only), 0)

        google_and_github = self._make_user('unknown_prov', password=None, google_uid='sub-only-g', google_email='g@example.invalid')
        SocialAccount.objects.create(user=google_and_github, provider='github', uid='gh-1', extra_data={})
        self.assertEqual(count_usable_auth_methods(google_and_github), 1)
        self.assertFalse(can_disconnect_provider(google_and_github, 'google'))
