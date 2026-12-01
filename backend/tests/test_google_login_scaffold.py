import os
import subprocess
import sys
import logging

from django.conf import settings
from django.test import SimpleTestCase, override_settings
from web.utils.logging import RedactOAuthCallback


class GoogleLoginScaffoldTests(SimpleTestCase):
    def test_development_access_log_redacts_oauth_callback_query(self):
        record = logging.LogRecord('django.server', logging.INFO, '', 1, 'GET %s',
                                   ('/accounts/google/login/callback/?code=secret-code&state=secret-state',), None)
        RedactOAuthCallback().filter(record)
        self.assertNotIn('secret-code', record.getMessage())
        self.assertNotIn('secret-state', record.getMessage())
    @override_settings(GOOGLE_LOGIN_ENABLED=False)
    def test_provider_is_disabled_and_cannot_auto_link_by_email(self):
        self.assertFalse(settings.GOOGLE_LOGIN_ENABLED)
        self.assertFalse(settings.SOCIALACCOUNT_EMAIL_AUTHENTICATION)
        self.assertFalse(settings.SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT)
        self.assertFalse(settings.SOCIALACCOUNT_STORE_TOKENS)
        self.assertEqual(self.client.post('/accounts/google/login/').status_code, 404)

    def test_incomplete_google_login_cannot_be_enabled(self):
        env = os.environ.copy()
        env['GOOGLE_LOGIN_ENABLED'] = 'True'
        env['GOOGLE_OAUTH_CLIENT_ID'] = ''
        env['GOOGLE_OAUTH_CLIENT_SECRET'] = ''
        proc = subprocess.run(
            [sys.executable, '-c', 'import django; django.setup(); from django.conf import settings; print(settings.GOOGLE_LOGIN_ENABLED)'],
            env=env, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout.strip(), 'False')

    def test_complete_google_configuration_enables_feature(self):
        env = os.environ.copy()
        env.update(GOOGLE_LOGIN_ENABLED='True', GOOGLE_OAUTH_CLIENT_ID='test-client',
                   GOOGLE_OAUTH_CLIENT_SECRET='test-secret')
        proc = subprocess.run(
            [sys.executable, '-c', 'import django; django.setup(); from django.conf import settings; print(settings.GOOGLE_LOGIN_ENABLED)'],
            env=env, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout.strip(), 'True')
