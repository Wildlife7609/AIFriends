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
    ForbiddenError,
    NotFoundError,
    ServiceUnavailableError,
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
from web.views.create.character.create import CharacterCreateView

User = get_user_model()


class _ExceptionTestView(APIView):
    """Isolate exception-handler test views from global auth/permission/throttle settings."""
    authentication_classes = []
    permission_classes = []
    throttle_classes = []


class _IntegrationConflictView(_ExceptionTestView):
    def post(self, request):
        raise ConflictError('Already linked.', ErrorCode.CONFLICT)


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

    def assertErrorPayload(self, data, code, msg, **extra):
        self.assertIs(data['result'], False)
        self.assertEqual(
            data,
            {'result': False, 'code': code, 'msg': msg, **extra},
        )

    def assertErrorResponse(self, response, status, code, msg, **extra):
        self.assertEqual(response.status_code, status)
        self.assertErrorPayload(response.data, code, msg, **extra)


class AppErrorTypesTest(SimpleTestCase):
    def test_http_semantic_subclasses_have_fixed_status_and_default_code(self):
        cases = [
            (BadRequestError, 'bad', 400, ErrorCode.BAD_REQUEST),
            (ForbiddenError, 'denied', 403, ErrorCode.FORBIDDEN),
            (NotFoundError, 'missing', 404, ErrorCode.NOT_FOUND),
            (ConflictError, 'conflict', 409, ErrorCode.CONFLICT),
            (ServiceUnavailableError, 'busy', 503, ErrorCode.SERVICE_UNAVAILABLE),
        ]
        for error_cls, msg, expected_status, expected_code in cases:
            exc = error_cls(msg)
            with self.subTest(error=error_cls.__name__):
                self.assertIsInstance(exc, AppError)
                self.assertEqual(exc.status_code, expected_status)
                self.assertEqual(exc.code, expected_code)
                payload = exc.to_payload()
                self.assertIs(payload['result'], False)
                self.assertEqual(
                    payload,
                    {'result': False, 'code': expected_code, 'msg': exc.msg},
                )

    def test_extra_is_isolated_from_top_level_mutation(self):
        source_extra = {'details': {'password': ['Too short.']}}
        exc = ConflictError('Cannot disconnect.', ErrorCode.CONFLICT, extra=source_extra)
        source_extra['details'] = {'password': ['Mutated!']}

        self.assertEqual(exc.status_code, 409)
        self.assertEqual(exc.code, ErrorCode.CONFLICT)
        self.assertEqual(
            exc.to_payload(),
            {
                'result': False,
                'code': ErrorCode.CONFLICT,
                'msg': 'Cannot disconnect.',
                'details': {'password': ['Too short.']},
            },
        )

    def test_rejects_empty_code_and_invalid_msg(self):
        for bad_msg in ('', '   ', None, 123):
            with self.subTest(msg=bad_msg), self.assertRaises(ValueError):
                BadRequestError(bad_msg)

        for bad_code in ('', '   ', 123, 'bad_request'):
            with self.subTest(code=bad_code), self.assertRaises(TypeError):
                BadRequestError('Valid message.', bad_code)

        # Swapping (code, msg) order is caught at runtime because 'bad' is not an ErrorCode.
        with self.assertRaises(TypeError):
            BadRequestError(ErrorCode.BAD_REQUEST, 'bad')

        # Base AppError has no default_code so omitting code raises TypeError.
        with self.assertRaises(TypeError):
            AppError('Missing code.')

    def test_enforces_wait_and_details_contracts(self):
        self.assertEqual(BadRequestError('bad', ErrorCode.BAD_REQUEST, extra={'wait': 0}).to_payload()['wait'], 0)
        self.assertIsNone(BadRequestError('bad', ErrorCode.BAD_REQUEST, extra={'wait': None}).to_payload()['wait'])
        self.assertEqual(BadRequestError('bad', ErrorCode.BAD_REQUEST, extra={'details': ['err']}).to_payload()['details'], ['err'])

        for bad_wait in (-1, 1.5, True, '10'):
            with self.subTest(wait=bad_wait), self.assertRaises(ValueError):
                BadRequestError('bad', ErrorCode.BAD_REQUEST, extra={'wait': bad_wait})

        for bad_details in ('plain string', 42, None):
            with self.subTest(details=bad_details), self.assertRaises(ValueError):
                BadRequestError('bad', ErrorCode.BAD_REQUEST, extra={'details': bad_details})

        with self.assertRaises(ValueError):
            BadRequestError('bad', ErrorCode.BAD_REQUEST, extra=['wait'])

    def test_extra_rejects_reserved_and_disallowed_keys(self):
        for key in ('result', 'code', 'msg'):
            with self.subTest(reserved_key=key), self.assertRaises(ValueError):
                BadRequestError('bad', ErrorCode.BAD_REQUEST, extra={key: 'override'})

        with self.assertRaises(ValueError):
            BadRequestError('bad', ErrorCode.BAD_REQUEST, extra={'arbitrary_field': 123})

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
        payload = mapped.to_payload()
        self.assertIs(payload['result'], False)
        self.assertEqual(
            payload,
            {'result': False, 'code': 'gemini_paid_required', 'msg': 'Billing required.'},
        )

    def test_invalid_upload_inherits_bad_request_error(self):
        exc = InvalidUpload('Image too large.')
        self.assertIsInstance(exc, BadRequestError)
        self.assertEqual(exc.status_code, 400)
        self.assertEqual(exc.code, ErrorCode.BAD_REQUEST)
        self.assertEqual(exc.msg, 'Image too large.')


class ApiExceptionHandlerTest(_ExceptionHandlerTestMixin, SimpleTestCase):
    def test_handles_app_error(self):
        response = self._dispatch_exception(
            ConflictError('Already linked.', ErrorCode.CONFLICT)
        )

        self.assertErrorResponse(response, 409, ErrorCode.CONFLICT, 'Already linked.')

    def test_handles_gemini_key_error_directly_through_entry_handler(self):
        exc = paid_required()
        response = self._dispatch_exception(exc)

        self.assertErrorResponse(response, 402, ErrorCode.GEMINI_PAID_REQUIRED, exc.msg)

    def test_business_503_preserves_public_message_and_logs_warning(self):
        with self.assertLogs('django', level='WARNING') as logs:
            response = self._dispatch_exception(
                ServiceUnavailableError('AI service is temporarily busy.', ErrorCode.SERVICE_UNAVAILABLE)
            )

        self.assertErrorResponse(
            response,
            503,
            ErrorCode.SERVICE_UNAVAILABLE,
            'AI service is temporarily busy.',
        )
        joined_logs = '\n'.join(logs.output)
        self.assertIn('AppError 503 (service_unavailable)', joined_logs)

    def test_drf_throttled_preserves_retry_after_header(self):
        response = self._dispatch_exception(Throttled(wait=12.2))

        self.assertEqual(response['Retry-After'], '13')
        self.assertErrorResponse(
            response,
            429,
            ErrorCode.THROTTLED,
            'Too many attempts. Please wait 13 seconds and try again.',
            wait=13,
        )

    def test_drf_throttled_handles_none_and_zero_wait(self):
        for wait_input, expected_wait in ((None, None), (0, 0)):
            with self.subTest(wait=wait_input):
                response = self._dispatch_exception(Throttled(wait=wait_input))
                self.assertErrorResponse(
                    response,
                    429,
                    ErrorCode.THROTTLED,
                    'Too many attempts. Please try again later.',
                    wait=expected_wait,
                )

    def test_drf_403_permission_denied_and_401_to_403_downgrade(self):
        response = self._dispatch_exception(PermissionDenied('Staff only.'))
        self.assertErrorResponse(response, 403, ErrorCode.FORBIDDEN, 'Staff only.')

        # When an authenticator returns no WWW-Authenticate header (e.g. SessionAuthentication),
        # DRF downgrades NotAuthenticated from 401 to 403 while we normalize code to 'unauthenticated'.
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
            ErrorCode.UNAUTHENTICATED,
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
        self.assertErrorResponse(response, 401, ErrorCode.UNAUTHENTICATED, 'Invalid token.')

    def test_drf_405_preserves_allow_header(self):
        class PostOnlyView(_ExceptionTestView):
            def post(self, request):
                return Response({'result': True})

        response = PostOnlyView.as_view()(self.factory.get('/api/test/post-only/'))

        self.assertEqual(response.status_code, 405)
        self.assertIn('POST', response['Allow'])
        self.assertIs(response.data['result'], False)
        self.assertEqual(response.data['code'], ErrorCode.METHOD_NOT_ALLOWED)

    def test_drf_validation_error_normalizes_msg_and_details(self):
        response = self._dispatch_exception(
            ValidationError({'detail': [], 'password': ['Must be at least 8 characters.']})
        )
        response.render()
        payload = json.loads(response.content)

        self.assertEqual(response.status_code, 400)
        self.assertErrorPayload(
            payload,
            ErrorCode.VALIDATION_ERROR,
            'Must be at least 8 characters.',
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
            ErrorCode.VALIDATION_ERROR,
            'Enter a valid email address.',
            details=nested,
        )

    def test_django_http404_normalized(self):
        response = self._dispatch_exception(Http404('Item missing.'))

        self.assertErrorResponse(response, 404, ErrorCode.NOT_FOUND, 'Item missing.')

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
        self.assertErrorPayload(payload, ErrorCode.CONFLICT, 'Already linked.')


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

        self.assertErrorResponse(resp500, 500, ErrorCode.INTERNAL_ERROR, INTERNAL_ERROR_MSG)
        self.assertNotIn('db_secret_999', str(resp500.data))
        self.assertNotIn('db_secret_999', '\n'.join(logs500.output))
        self.assertIn('[REDACTED]', '\n'.join(logs500.output))

        with self.assertLogs('django', level='ERROR') as logs502:
            resp502 = self._dispatch_exception(UpstreamGatewayError())

        self.assertErrorResponse(resp502, 502, ErrorCode.INTERNAL_ERROR, INTERNAL_ERROR_MSG)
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

        self.assertErrorResponse(response, 500, ErrorCode.INTERNAL_ERROR, INTERNAL_ERROR_MSG)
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

        self.assertErrorResponse(response, 500, ErrorCode.INTERNAL_ERROR, INTERNAL_ERROR_MSG)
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

        self.assertErrorResponse(response, 500, ErrorCode.INTERNAL_ERROR, INTERNAL_ERROR_MSG)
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
                raise ConflictError('Conflict after write.', ErrorCode.CONFLICT)

        request = self.factory.post('/api/test/atomic-app-error/')
        with patch.dict(connection.settings_dict, {'ATOMIC_REQUESTS': True}):
            with transaction.atomic():
                response = WriteThenAppErrorView.as_view()(request)
                self.assertErrorResponse(response, 409, ErrorCode.CONFLICT, 'Conflict after write.')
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
                self.assertErrorResponse(response, 500, ErrorCode.INTERNAL_ERROR, INTERNAL_ERROR_MSG)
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
                    ErrorCode.VALIDATION_ERROR,
                    'Invalid value.',
                    details={'field': ['Invalid value.']},
                )
                self.assertTrue(transaction.get_rollback())

        self.assertEqual(len(created_ids), 1)
        self.assertFalse(User.objects.filter(pk=created_ids[0]).exists())

    def test_character_create_rolls_back_on_unexpected_exception(self):
        user = User.objects.create_user(username='rollback_create_char_user', password='password123')
        fake_image = SimpleUploadedFile('avatar.jpg', b'valid-image', content_type='image/jpeg')

        request = self.factory.post(
            '/api/create/character/create/',
            {'name': 'RollbackChar', 'profile': 'A test profile.'},
        )
        force_authenticate(request, user=user)

        with patch('web.views.create.character.create.cleaned_upload', return_value=fake_image), patch(
            'web.views.create.character.create.CharacterDetail.objects.create',
            side_effect=RuntimeError('db write boom'),
        ), self.assertLogs('django', level='ERROR'):
            response = CharacterCreateView.as_view()(request)

        self.assertErrorResponse(response, 500, ErrorCode.INTERNAL_ERROR, INTERNAL_ERROR_MSG)
        self.assertFalse(Character.objects.filter(name='RollbackChar').exists())

    def test_character_create_invalid_upload_propagates_with_code(self):
        user = User.objects.create_user(username='invalid_upload_char_user', password='password123')
        request = self.factory.post(
            '/api/create/character/create/',
            {'name': 'BadUploadChar', 'profile': 'A test profile.'},
        )
        force_authenticate(request, user=user)

        with patch(
            'web.views.create.character.create.cleaned_upload',
            side_effect=InvalidUpload('Photo must be a JPEG, PNG, WebP or GIF image.'),
        ):
            response = CharacterCreateView.as_view()(request)

        self.assertErrorResponse(
            response,
            400,
            ErrorCode.BAD_REQUEST,
            'Photo must be a JPEG, PNG, WebP or GIF image.',
        )

    def test_translate_gemini_errors_maps_sdk_errors_and_propagates_unknown(self):
        class QuotaView(_ExceptionTestView):
            def get(self, request):
                with translate_gemini_errors():
                    raise RuntimeError('429 RESOURCE_EXHAUSTED')

        quota_response = QuotaView.as_view()(self.factory.get('/api/test/gemini-quota/'))
        self.assertEqual(quota_response.status_code, 429)
        self.assertIs(quota_response.data['result'], False)
        self.assertEqual(quota_response.data['code'], ErrorCode.GEMINI_QUOTA_EXCEEDED)

        class UnknownView(_ExceptionTestView):
            def get(self, request):
                with translate_gemini_errors():
                    raise RuntimeError('unexpected sdk failure secret=abc123')

        with self.assertLogs('django', level='ERROR') as logs:
            unknown_response = UnknownView.as_view()(self.factory.get('/api/test/gemini-unknown/'))
        self.assertErrorResponse(unknown_response, 500, ErrorCode.INTERNAL_ERROR, INTERNAL_ERROR_MSG)
        self.assertNotIn('abc123', '\n'.join(logs.output))
