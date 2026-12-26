import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, transaction
from django.http import Http404
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import path
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import (
    APIException,
    AuthenticationFailed,
    PermissionDenied,
    Throttled,
    ValidationError,
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.test import APIClient, APIRequestFactory, force_authenticate
from rest_framework.views import APIView

from web.models.character import Character
from web.utils.errors import (
    AppError,
    BadRequestError,
    ConflictError,
    ErrorCode,
    NotFoundError,
)
from web.utils.exception_handler import INTERNAL_ERROR_MSG
from web.utils.logging import redact_secrets
from web.utils.gemini_key import (
    GeminiKeyError,
    key_missing,
    paid_required,
    quota_exceeded,
    service_unavailable,
    translate_gemini_errors,
)
from web.utils.uploads import InvalidUpload
from web.views.character import CharacterCreateView

User = get_user_model()


class _ExceptionTestView(APIView):
    """Isolate exception-handler test views from global auth/permission/throttle settings."""
    authentication_classes = []
    permission_classes = []
    throttle_classes = []


class _IntegrationConflictView(_ExceptionTestView):
    def post(self, request):
        raise ConflictError('Already linked.', ErrorCode.SESSION_MISMATCH)


urlpatterns = [
    path('api/test/integration-conflict/', _IntegrationConflictView.as_view()),
]


class _BearerHeaderAuth(BaseAuthentication):
    def authenticate(self, request):
        raise AuthenticationFailed('Invalid token.')

    def authenticate_header(self, request):
        return 'Bearer realm="api"'


class _ExceptionHandlerTestMixin:
    def setUp(self):
        super().setUp()
        self.factory = APIRequestFactory()

    def _dispatch_exception(self, exc):
        class RaiseView(_ExceptionTestView):
            def get(self, request):
                raise exc

        request = self.factory.get('/api/test/')
        return RaiseView.as_view()(request)

    def assertErrorPayload(self, data, msg, *, code=None, **extra):
        expected = {'msg': msg, **extra}
        if code is not None:
            expected['code'] = code
        self.assertNotIn('result', data)
        if code is None:
            self.assertNotIn('code', data)
        self.assertEqual(data, expected)

    def assertErrorResponse(self, response, status, msg, *, code=None, **extra):
        self.assertEqual(response.status_code, status)
        self.assertErrorPayload(response.data, msg, code=code, **extra)


class AppErrorTypesTest(SimpleTestCase):
    def test_http_semantic_subclasses_have_fixed_status_and_optional_code(self):
        cases = [
            (BadRequestError, 'bad', 400),
            (NotFoundError, 'missing', 404),
            (ConflictError, 'conflict', 409),
        ]
        for error_cls, msg, expected_status in cases:
            exc = error_cls(msg)
            with self.subTest(error=error_cls.__name__):
                self.assertIsInstance(exc, AppError)
                self.assertEqual(exc.status_code, expected_status)
                self.assertIsNone(exc.code)
                payload = exc.to_payload()
                self.assertEqual(payload, {'msg': exc.msg})

        coded = ConflictError('Wrong account.', ErrorCode.SESSION_MISMATCH)
        self.assertEqual(coded.code, ErrorCode.SESSION_MISMATCH)
        self.assertEqual(
            coded.to_payload(),
            {'code': ErrorCode.SESSION_MISMATCH, 'msg': 'Wrong account.'},
        )

    def test_rejects_invalid_code_and_invalid_msg(self):
        for bad_msg in ('', '   ', None, 123):
            with self.subTest(msg=bad_msg), self.assertRaises(ValueError):
                BadRequestError(bad_msg)

        for bad_code in ('', '   ', 123, 'bad_request'):
            with self.subTest(code=bad_code), self.assertRaises(TypeError):
                BadRequestError('Valid message.', bad_code)

        # Swapping (code, msg) order is caught at runtime because 'bad' is not an ErrorCode.
        with self.assertRaises(TypeError):
            BadRequestError(ErrorCode.SESSION_MISMATCH, 'bad')

        # Base AppError allows omitting code for plain status-driven errors.
        plain = AppError('Plain error.')
        self.assertIsNone(plain.code)
        self.assertEqual(plain.to_payload(), {'msg': 'Plain error.'})

    def test_gemini_key_error_inherits_app_error_and_maps_status(self):
        self.assertIsInstance(key_missing(), AppError)
        self.assertEqual(key_missing().status_code, 400)
        self.assertEqual(key_missing().status, 400)
        self.assertEqual(paid_required().status_code, 402)
        self.assertEqual(quota_exceeded().status_code, 429)
        self.assertEqual(service_unavailable().status_code, 503)

        mapped = GeminiKeyError('Billing required.', ErrorCode.GEMINI_PAID_REQUIRED)
        self.assertEqual(mapped.status_code, 402)
        self.assertEqual(mapped.status, 402)
        self.assertEqual(
            mapped.to_payload(),
            {'code': 'gemini_paid_required', 'msg': 'Billing required.'},
        )

    def test_invalid_upload_inherits_bad_request_error(self):
        exc = InvalidUpload('Image too large.')
        self.assertIsInstance(exc, BadRequestError)
        self.assertEqual(exc.status_code, 400)
        self.assertIsNone(exc.code)
        self.assertEqual(exc.msg, 'Image too large.')


class ApiExceptionHandlerTest(_ExceptionHandlerTestMixin, SimpleTestCase):
    def test_handles_app_error(self):
        plain_response = self._dispatch_exception(ConflictError('Already linked.'))
        self.assertErrorResponse(plain_response, 409, 'Already linked.')

        coded_response = self._dispatch_exception(
            ConflictError('Wrong account.', ErrorCode.SESSION_MISMATCH)
        )
        self.assertErrorResponse(
            coded_response,
            409,
            'Wrong account.',
            code=ErrorCode.SESSION_MISMATCH,
        )

    def test_handles_gemini_key_error_directly_through_entry_handler(self):
        exc = paid_required()
        response = self._dispatch_exception(exc)

        self.assertErrorResponse(response, 402, exc.msg, code=ErrorCode.GEMINI_PAID_REQUIRED)

    def test_business_503_preserves_public_message_and_logs_warning(self):
        exc = service_unavailable()
        with self.assertLogs('django', level='WARNING') as logs:
            response = self._dispatch_exception(exc)

        self.assertErrorResponse(
            response,
            503,
            exc.msg,
            code=ErrorCode.SERVICE_UNAVAILABLE,
        )
        joined_logs = '\n'.join(logs.output)
        self.assertIn('AppError 503 (service_unavailable)', joined_logs)

        class UpstreamImageError(AppError):
            status_code = 502

        with self.assertLogs('django', level='WARNING') as codeless_logs:
            codeless_response = self._dispatch_exception(UpstreamImageError('Image backend failed.'))

        self.assertErrorResponse(codeless_response, 502, 'Image backend failed.')
        self.assertIn('AppError 502 (UpstreamImageError)', '\n'.join(codeless_logs.output))

    def test_drf_throttled_preserves_retry_after_header(self):
        response = self._dispatch_exception(Throttled(wait=12.2))

        self.assertEqual(response['Retry-After'], '13')
        self.assertErrorResponse(
            response,
            429,
            'Too many attempts. Please wait 13 seconds and try again.',
            code=ErrorCode.THROTTLED,
            wait=13,
        )

    def test_drf_throttled_handles_none_and_zero_wait(self):
        for wait_input, expected_wait in ((None, None), (0, 0)):
            with self.subTest(wait=wait_input):
                response = self._dispatch_exception(Throttled(wait=wait_input))
                self.assertErrorResponse(
                    response,
                    429,
                    'Too many attempts. Please try again later.',
                    code=ErrorCode.THROTTLED,
                    wait=expected_wait,
                )

    def test_drf_403_permission_denied_and_401_to_403_downgrade(self):
        response = self._dispatch_exception(PermissionDenied('Staff only.'))
        self.assertErrorResponse(response, 403, 'Staff only.')

        # When an authenticator returns no WWW-Authenticate header (e.g. SessionAuthentication),
        # DRF downgrades NotAuthenticated from 401 to 403.
        class _NoHeaderAuth(BaseAuthentication):
            def authenticate(self, request):
                return None

        class NoAuthHeaderProtectedView(APIView):
            authentication_classes = [_NoHeaderAuth]
            permission_classes = [IsAuthenticated]
            throttle_classes = []

            def get(self, request):
                return Response({'result': True})

        downgraded = NoAuthHeaderProtectedView.as_view()(self.factory.get('/api/test/no-auth-header/'))
        self.assertNotIn('WWW-Authenticate', downgraded)
        self.assertErrorResponse(
            downgraded,
            403,
            'Authentication credentials were not provided.',
        )

    def test_drf_401_preserves_www_authenticate_header(self):
        class ProtectedView(APIView):
            authentication_classes = [_BearerHeaderAuth]
            permission_classes = [IsAuthenticated]
            throttle_classes = []

            def get(self, request):
                return Response({'result': True})

        response = ProtectedView.as_view()(self.factory.get('/api/test/protected/'))

        self.assertEqual(response['WWW-Authenticate'], 'Bearer realm="api"')
        self.assertErrorResponse(response, 401, 'Invalid token.')

    def test_drf_405_preserves_allow_header(self):
        class PostOnlyView(_ExceptionTestView):
            def post(self, request):
                return Response({'result': True})

        response = PostOnlyView.as_view()(self.factory.get('/api/test/post-only/'))

        self.assertEqual(response.status_code, 405)
        self.assertIn('POST', response['Allow'])
        self.assertNotIn('result', response.data)
        self.assertNotIn('code', response.data)
        self.assertIn('msg', response.data)

    def test_drf_validation_error_normalizes_msg_and_details(self):
        response = self._dispatch_exception(
            ValidationError({'detail': [], 'password': ['Must be at least 8 characters.']})
        )
        response.render()
        payload = json.loads(response.content)

        self.assertEqual(response.status_code, 400)
        self.assertErrorPayload(
            payload,
            'Must be at least 8 characters.',
            code=ErrorCode.VALIDATION_ERROR,
            details={'detail': [], 'password': ['Must be at least 8 characters.']},
        )

    def test_drf_nested_validation_error_extracts_first_message(self):
        nested = {'profile': {'email': ['Enter a valid email address.']}}
        response = self._dispatch_exception(ValidationError(nested))
        response.render()
        payload = json.loads(response.content)

        self.assertEqual(response.status_code, 400)
        self.assertErrorPayload(
            payload,
            'Enter a valid email address.',
            code=ErrorCode.VALIDATION_ERROR,
            details=nested,
        )

    def test_django_http404_normalized(self):
        response = self._dispatch_exception(Http404('Item missing.'))

        self.assertErrorResponse(response, 404, 'Item missing.')

    @override_settings(API_PROPAGATE_UNHANDLED_EXCEPTIONS=True)
    def test_unhandled_exception_propagates_when_debug_switch_enabled(self):
        with self.assertRaisesMessage(RuntimeError, 'debug_visible_crash'):
            self._dispatch_exception(RuntimeError('debug_visible_crash'))

    @override_settings(ROOT_URLCONF=__name__)
    def test_api_client_end_to_end_json_rendering(self):
        client = APIClient()
        response = client.post(
            '/api/test/integration-conflict/',
            HTTP_ACCEPT='application/json',
        )

        self.assertEqual(response.status_code, 409)
        self.assertIn('application/json', response['Content-Type'])
        payload = json.loads(response.content)
        self.assertErrorPayload(payload, 'Already linked.', code=ErrorCode.SESSION_MISMATCH)


class ExceptionLoggingTest(_ExceptionHandlerTestMixin, SimpleTestCase):
    def test_drf_5xx_sanitizes_response_preserves_status_and_logs_redacted(self):
        class UpstreamGatewayError(APIException):
            status_code = 502
            default_detail = 'Upstream secret=gw_secret_888'
            default_code = ''

        with self.assertLogs('django', level='ERROR') as logs500:
            resp500 = self._dispatch_exception(
                APIException('Database connection failed: password=db_secret_999')
            )

        self.assertErrorResponse(resp500, 500, INTERNAL_ERROR_MSG)
        self.assertNotIn('db_secret_999', str(resp500.data))
        self.assertNotIn('db_secret_999', '\n'.join(logs500.output))
        self.assertIn('[REDACTED]', '\n'.join(logs500.output))

        with self.assertLogs('django', level='ERROR') as logs502:
            resp502 = self._dispatch_exception(UpstreamGatewayError())

        self.assertErrorResponse(resp502, 502, INTERNAL_ERROR_MSG)
        self.assertNotIn('gw_secret_888', '\n'.join(logs502.output))

    def test_unhandled_500_sanitizes_response_and_logs_without_secrets(self):
        class CrashView(_ExceptionTestView):
            def post(self, request):
                raise RuntimeError('db_secret_leak_xyz')

        request = self.factory.post(
            '/api/test/crash/?code=oauth_secret_code_999',
            {'password': 'super_secret_password_888'},
            format='json',
            HTTP_AUTHORIZATION='Bearer jwt_secret_token_777',
        )
        with self.assertLogs('django', level='ERROR') as logs:
            response = CrashView.as_view()(request)

        self.assertErrorResponse(response, 500, INTERNAL_ERROR_MSG)
        self.assertNotIn('db_secret_leak_xyz', str(response.data))
        self.assertNotIn('RuntimeError', str(response.data))

        # Policy: logs retain diagnostic context (view, path, exception type) while
        # stripping request query strings, request body, and Authorization headers.
        joined_logs = '\n'.join(logs.output)
        self.assertIn('CrashView', joined_logs)
        self.assertIn('/api/test/crash/', joined_logs)
        self.assertIn('RuntimeError', joined_logs)
        self.assertNotIn('oauth_secret_code_999', joined_logs)
        self.assertNotIn('super_secret_password_888', joined_logs)
        self.assertNotIn('jwt_secret_token_777', joined_logs)

    def test_unhandled_500_redacts_secrets_in_exception_message_and_traceback(self):
        class SecretLeakCrashView(_ExceptionTestView):
            def post(self, request):
                raise RuntimeError(
                    'GEMINI_API_KEY=SECRET_TEST_VALUE '
                    'Authorization: Bearer jwt_secret_leak_777 '
                    'password=pwd_secret_leak_888'
                )

        request = self.factory.post('/api/test/secret-crash/')
        with self.assertLogs('django', level='ERROR') as logs:
            response = SecretLeakCrashView.as_view()(request)

        self.assertErrorResponse(response, 500, INTERNAL_ERROR_MSG)
        joined_logs = '\n'.join(logs.output)
        self.assertIn('SecretLeakCrashView', joined_logs)
        self.assertIn('[REDACTED]', joined_logs)
        self.assertNotIn('SECRET_TEST_VALUE', joined_logs)
        self.assertNotIn('jwt_secret_leak_777', joined_logs)
        self.assertNotIn('pwd_secret_leak_888', joined_logs)

    def test_unhandled_500_falls_back_safely_when_redaction_fails(self):
        with patch('web.utils.exception_handler.redact_secrets', side_effect=RuntimeError('regex boom')), self.assertLogs(
            'django', level='ERROR'
        ) as logs:
            response = self._dispatch_exception(RuntimeError('raw_secret_value_should_never_log'))

        self.assertErrorResponse(response, 500, INTERNAL_ERROR_MSG)
        joined_logs = '\n'.join(logs.output)
        self.assertIn('RuntimeError: Traceback unavailable.', joined_logs)
        self.assertNotIn('raw_secret_value_should_never_log', joined_logs)

    def test_redact_secrets_covers_dict_json_quoted_spaces_api_keys_and_query_params(self):
        raw = (
            "{'password': 'dict_secret_123'} "
            '{"access_token": "json_secret_jwt_456", "api_key": "json_key_789"} '
            'password="my secret phrase with spaces" '
            'key=AIzaSyD1234567890abcdefghijkLMNOP '
            'https://example.com/callback?code=oauth_code_111&state=csrf_state_222'
        )
        redacted = redact_secrets(raw)

        for leaked in (
            'dict_secret_123',
            'json_secret_jwt_456',
            'json_key_789',
            'my secret phrase with spaces',
            'AIzaSyD1234567890abcdefghijkLMNOP',
            'oauth_code_111',
            'csrf_state_222',
        ):
            self.assertNotIn(leaked, redacted)
        self.assertIn('[REDACTED]', redacted)


class ExceptionRollbackTest(_ExceptionHandlerTestMixin, TestCase):
    def test_handler_marks_rollback_under_outer_atomic_requests_for_app_error(self):
        """
        Simulate ATOMIC_REQUESTS=True: the outer atomic block wraps the entire view dispatch.
        Because DRF catches AppError and returns a Response, the DB write will only roll back
        if api_exception_handler explicitly calls set_rollback().
        """
        created_ids = []

        class WriteThenAppErrorView(_ExceptionTestView):
            def post(self, request):
                user = User.objects.create(username='rollback_app_error_user')
                created_ids.append(user.pk)
                raise ConflictError('Conflict after write.')

        request = self.factory.post('/api/test/atomic-app-error/')
        with patch.dict(connection.settings_dict, {'ATOMIC_REQUESTS': True}):
            with transaction.atomic():
                response = WriteThenAppErrorView.as_view()(request)
                self.assertErrorResponse(response, 409, 'Conflict after write.')
                self.assertTrue(transaction.get_rollback())

        self.assertEqual(len(created_ids), 1)
        self.assertFalse(User.objects.filter(pk=created_ids[0]).exists())

    def test_handler_marks_rollback_under_outer_atomic_requests_for_unhandled_500(self):
        """
        Same ATOMIC_REQUESTS=True guarantee for unhandled 500 exceptions caught by our handler.
        """
        created_ids = []

        class WriteThenCrashView(_ExceptionTestView):
            def post(self, request):
                user = User.objects.create(username='rollback_500_user')
                created_ids.append(user.pk)
                raise RuntimeError('boom')

        request = self.factory.post('/api/test/atomic-crash/')
        with self.assertLogs('django', level='ERROR'), patch.dict(
            connection.settings_dict, {'ATOMIC_REQUESTS': True}
        ):
            with transaction.atomic():
                response = WriteThenCrashView.as_view()(request)
                self.assertErrorResponse(response, 500, INTERNAL_ERROR_MSG)
                self.assertTrue(transaction.get_rollback())

        self.assertEqual(len(created_ids), 1)
        self.assertFalse(User.objects.filter(pk=created_ids[0]).exists())

    def test_handler_marks_rollback_under_outer_atomic_requests_for_drf_exception(self):
        created_ids = []

        class WriteThenValidationErrorView(_ExceptionTestView):
            def post(self, request):
                user = User.objects.create(username='rollback_drf_error_user')
                created_ids.append(user.pk)
                raise ValidationError({'field': ['Invalid value.']})

        request = self.factory.post('/api/test/atomic-drf-error/')
        with patch.dict(connection.settings_dict, {'ATOMIC_REQUESTS': True}):
            with transaction.atomic():
                response = WriteThenValidationErrorView.as_view()(request)
                self.assertErrorResponse(
                    response,
                    400,
                    'Invalid value.',
                    code=ErrorCode.VALIDATION_ERROR,
                    details={'field': ['Invalid value.']},
                )
                self.assertTrue(transaction.get_rollback())

        self.assertEqual(len(created_ids), 1)
        self.assertFalse(User.objects.filter(pk=created_ids[0]).exists())

    def test_character_create_rolls_back_on_unexpected_exception(self):
        user = User.objects.create_user(username='rollback_create_char_user', password='password123')
        fake_photo = SimpleUploadedFile('avatar.jpg', b'valid-image', content_type='image/jpeg')
        fake_bg = SimpleUploadedFile('bg.jpg', b'valid-image', content_type='image/jpeg')

        request = self.factory.post(
            '/api/create/character/create/',
            {
                'name': 'RollbackChar',
                'profile': 'A test profile.',
                'photo': fake_photo,
                'background_image': fake_bg,
            },
        )
        force_authenticate(request, user=user)

        with patch('web.services.character_service.clean_image', return_value=fake_photo), patch(
            'web.models.character.CharacterDetail.save',
            side_effect=RuntimeError('db write boom'),
        ), self.assertLogs('django', level='ERROR'):
            response = CharacterCreateView.as_view()(request)

        self.assertErrorResponse(response, 500, INTERNAL_ERROR_MSG)
        self.assertFalse(Character.objects.filter(name='RollbackChar').exists())

    def test_character_create_invalid_upload_propagates_without_generic_code(self):
        user = User.objects.create_user(username='invalid_upload_char_user', password='password123')
        fake_photo = SimpleUploadedFile('avatar.jpg', b'not-an-image', content_type='image/jpeg')
        fake_bg = SimpleUploadedFile('bg.jpg', b'not-an-image', content_type='image/jpeg')
        request = self.factory.post(
            '/api/create/character/create/',
            {
                'name': 'BadUploadChar',
                'profile': 'A test profile.',
                'photo': fake_photo,
                'background_image': fake_bg,
            },
        )
        force_authenticate(request, user=user)

        with patch(
            'web.services.character_service.clean_image',
            side_effect=InvalidUpload('Photo must be a JPEG, PNG, WebP or GIF image.'),
        ):
            response = CharacterCreateView.as_view()(request)

        self.assertErrorResponse(
            response,
            400,
            'Photo must be a JPEG, PNG, WebP or GIF image.',
        )

    def test_translate_gemini_errors_maps_sdk_errors_and_propagates_unknown(self):
        class QuotaView(_ExceptionTestView):
            def get(self, request):
                with translate_gemini_errors():
                    raise RuntimeError('429 RESOURCE_EXHAUSTED')

        quota_response = QuotaView.as_view()(self.factory.get('/api/test/gemini-quota/'))
        self.assertEqual(quota_response.status_code, 429)
        self.assertNotIn('result', quota_response.data)
        self.assertEqual(quota_response.data['code'], ErrorCode.GEMINI_QUOTA_EXCEEDED)

        class UnknownView(_ExceptionTestView):
            def get(self, request):
                with translate_gemini_errors():
                    raise RuntimeError('unexpected sdk failure secret=abc123')

        with self.assertLogs('django', level='ERROR') as logs:
            unknown_response = UnknownView.as_view()(self.factory.get('/api/test/gemini-unknown/'))
        self.assertErrorResponse(unknown_response, 500, INTERNAL_ERROR_MSG)
        self.assertNotIn('abc123', '\n'.join(logs.output))
