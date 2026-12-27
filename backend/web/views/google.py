"""HTTP views and OAuth entry/callback endpoints for Google sign-in and account linking."""
import logging
import secrets
import time
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit, urlunsplit

from django.conf import settings
from django.contrib.auth import logout
from django.contrib.auth.models import User
from django.db import transaction
from django.http import HttpResponse, HttpResponseRedirect
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from allauth.socialaccount.models import SocialAccount
from allauth.socialaccount.providers.google.views import oauth2_callback, oauth2_login
from web.services.auth_methods import (
    can_disconnect_provider,
    check_password_bounded,
    get_auth_methods,
    get_google_account,
    has_usable_password,
    revoke_all_and_reissue_tokens,
    set_refresh_cookie,
)
from web.services.google_auth import (
    BRIDGE_MARKER,
    CONNECT_INTENT_MARKER,
    INTENT_TTL_SECONDS,
    REAUTH_INTENT_MARKER,
    clear_auth_flow_session_markers,
    connect_redirect,
    error_redirect,
    intent_error_redirect,
    pop_state_intent,
    reauth_redirect,
    remember_state_intent,
    safe_compare_digest,
)
from web.utils.errors import BadRequestError
from web.utils.throttling import RealIPScopedRateThrottle

logger = logging.getLogger(__name__)


@method_decorator(never_cache, name='dispatch')
class GoogleConfigView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({'enabled': settings.GOOGLE_LOGIN_ENABLED, 'csrf_token': get_token(request._request)})


@method_decorator(never_cache, name='dispatch')
class GoogleConnectInitView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [RealIPScopedRateThrottle]
    throttle_scope = 'account_security'

    def post(self, request):
        if not settings.GOOGLE_LOGIN_ENABLED:
            raise BadRequestError('Google sign-in is currently unavailable.')

        if not isinstance(request.data, dict):
            raise BadRequestError('Invalid request.')

        user = request.user
        if SocialAccount.objects.filter(user=user, provider='google').exists():
            raise BadRequestError('Your account is already connected to a Google account.')

        if not has_usable_password(user):
            raise BadRequestError('A password is required to verify your identity before connecting Google.')

        password = request.data.get('password', '')
        if not check_password_bounded(user, password):
            raise BadRequestError('Incorrect password.')

        connect_token = secrets.token_urlsafe(32)
        request._request.session[CONNECT_INTENT_MARKER] = {
            'user_id': user.id,
            'pw_hash': user.get_session_auth_hash(),
            'token': connect_token,
            'issued_at': time.time(),
        }
        return Response({
            'msg': 'Ready to connect Google.',
            'data': {
                'csrf_token': get_token(request._request),
                'connect_token': connect_token,
            },
        })


@method_decorator(never_cache, name='dispatch')
class GoogleDisconnectView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [RealIPScopedRateThrottle]
    throttle_scope = 'account_security'

    def post(self, request):
        if not isinstance(request.data, dict):
            raise BadRequestError('Invalid request.')

        user = request.user
        password = request.data.get('password', '')

        # Run pre-checks and PBKDF2 verification OUTSIDE transaction.atomic() so SQLite's
        # IMMEDIATE write lock is never held during slow password hashing.
        if not SocialAccount.objects.filter(user=user, provider='google').exists():
            raise BadRequestError('No Google account is connected.')

        if not can_disconnect_provider(user, 'google'):
            raise BadRequestError(
                'Set a password before disconnecting Google so you can still sign in to your account.'
            )

        if not check_password_bounded(user, password):
            raise BadRequestError('Incorrect password.')
        expected_pw_hash = user.password

        with transaction.atomic():
            target_user = User.objects.select_for_update().filter(pk=user.id, is_active=True).first()
            if target_user is None:
                raise BadRequestError('Account unavailable.')

            if not SocialAccount.objects.filter(user=target_user, provider='google').exists():
                raise BadRequestError('No Google account is connected.')

            if not can_disconnect_provider(target_user, 'google'):
                raise BadRequestError(
                    'Set a password before disconnecting Google so you can still sign in to your account.'
                )

            if not has_usable_password(target_user) or not safe_compare_digest(target_user.password, expected_pw_hash):
                raise BadRequestError('Incorrect password.')

            SocialAccount.objects.filter(user=target_user, provider='google').delete()
            new_refresh = revoke_all_and_reissue_tokens(target_user)

        clear_auth_flow_session_markers(getattr(request._request, 'session', None))
        response = Response({
            'msg': 'Google account disconnected.',
            'data': {
                'access_token': str(new_refresh.access_token),
                'auth_methods': get_auth_methods(target_user),
            },
        })
        set_refresh_cookie(response, new_refresh)
        return response


@method_decorator(never_cache, name='dispatch')
class GoogleReauthInitView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [RealIPScopedRateThrottle]
    throttle_scope = 'account_security'

    def post(self, request):
        if not settings.GOOGLE_LOGIN_ENABLED:
            raise BadRequestError('Google sign-in is currently unavailable.')

        user = request.user
        if has_usable_password(user):
            raise BadRequestError('Your account already has a password. Use Change Password instead.')

        google_account = get_google_account(user)
        if google_account is None:
            raise BadRequestError('No Google account is connected.')

        reauth_token = secrets.token_urlsafe(32)
        request._request.session[REAUTH_INTENT_MARKER] = {
            'user_id': user.id,
            'expected_sub': google_account.uid,
            'token': reauth_token,
            'issued_at': time.time(),
        }
        return Response({
            'msg': 'Ready to verify with Google.',
            'data': {
                'csrf_token': get_token(request._request),
                'reauth_token': reauth_token,
            },
        })


@require_POST
@csrf_protect
def google_start(request):
    class LoginScope:
        throttle_scope = 'login'
    if not RealIPScopedRateThrottle().allow_request(Request(request), LoginScope()):
        return HttpResponse('Too many requests. Please try again later.', status=429)
    # The entry point accepts no caller-selected provider options or scopes.
    if request.GET or set(request.POST) - {'csrfmiddlewaretoken'}:
        return HttpResponse('Invalid sign-in request.', status=400)
    response = oauth2_login(request)
    if response.status_code != 302:
        return response
    parts = urlsplit(response['Location'])
    state_values = parse_qs(parts.query).get('state', [])
    states = request.session.get('socialaccount_states', {})
    if len(state_values) != 1 or state_values[0] not in states:
        return error_redirect('google_error')
    # Bind a fresh OIDC nonce to this particular allauth state, including in
    # parallel tabs, and validate the returned ID token's claim in the adapter.
    nonce = secrets.token_urlsafe(32)
    states[state_values[0]][0]['aifriends_nonce'] = nonce
    states[state_values[0]][0]['aifriends_intent'] = 'login'
    request.session['socialaccount_states'] = states
    remember_state_intent(request.session, state_values[0], 'login')
    query = parse_qsl(parts.query, keep_blank_values=True)
    query.append(('nonce', nonce))
    response['Location'] = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
    return response


@require_POST
@csrf_protect
def google_connect_start(request):
    if request.GET or set(request.POST) - {'csrfmiddlewaretoken', 'connect_token'}:
        return HttpResponse('Invalid connect request.', status=400)

    connect_token = request.POST.get('connect_token', '')
    marker = request.session.pop(CONNECT_INTENT_MARKER, None)
    valid_marker = (
        isinstance(marker, dict)
        and isinstance(marker.get('user_id'), int)
        and not isinstance(marker.get('user_id'), bool)
        and isinstance(marker.get('token'), str)
        and isinstance(marker.get('issued_at'), (int, float))
        and 0 <= time.time() - marker['issued_at'] <= INTENT_TTL_SECONDS
        and isinstance(connect_token, str)
        and safe_compare_digest(marker['token'], connect_token)
    )
    if not valid_marker:
        # Rate-limit invalid/forged connect_token floods by real client IP.
        class SecurityScope:
            throttle_scope = 'account_security'
        if not RealIPScopedRateThrottle().allow_request(Request(request), SecurityScope()):
            return HttpResponse('Too many requests. Please try again later.', status=429)
        return connect_redirect('expired')

    target_user = User.objects.filter(pk=marker['user_id'], is_active=True).first()
    if target_user is None:
        return connect_redirect('error')

    marker_pw_hash = marker.get('pw_hash')
    if not safe_compare_digest(target_user.get_session_auth_hash(), marker_pw_hash):
        return connect_redirect('expired')

    response = oauth2_login(request)
    if response.status_code != 302:
        return response
    parts = urlsplit(response['Location'])
    state_values = parse_qs(parts.query).get('state', [])
    states = request.session.get('socialaccount_states', {})
    if len(state_values) != 1 or state_values[0] not in states:
        return connect_redirect('error')

    nonce = secrets.token_urlsafe(32)
    states[state_values[0]][0]['aifriends_nonce'] = nonce
    states[state_values[0]][0]['aifriends_intent'] = 'connect'
    states[state_values[0]][0]['aifriends_user_id'] = target_user.id
    states[state_values[0]][0]['aifriends_pw_hash'] = marker_pw_hash
    states[state_values[0]][0]['aifriends_issued_at'] = time.time()
    request.session['socialaccount_states'] = states
    remember_state_intent(request.session, state_values[0], 'connect')

    query = parse_qsl(parts.query, keep_blank_values=True)
    query.append(('nonce', nonce))
    query.append(('prompt', 'select_account'))
    response['Location'] = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
    return response


@require_POST
@csrf_protect
def google_reauth_start(request):
    if request.GET or set(request.POST) - {'csrfmiddlewaretoken', 'reauth_token'}:
        return HttpResponse('Invalid reauth request.', status=400)

    reauth_token = request.POST.get('reauth_token', '')
    marker = request.session.pop(REAUTH_INTENT_MARKER, None)
    valid_marker = (
        isinstance(marker, dict)
        and isinstance(marker.get('user_id'), int)
        and not isinstance(marker.get('user_id'), bool)
        and isinstance(marker.get('expected_sub'), str)
        and bool(marker.get('expected_sub'))
        and isinstance(marker.get('token'), str)
        and isinstance(marker.get('issued_at'), (int, float))
        and 0 <= time.time() - marker['issued_at'] <= INTENT_TTL_SECONDS
        and isinstance(reauth_token, str)
        and safe_compare_digest(marker['token'], reauth_token)
    )
    if not valid_marker:
        # Rate-limit invalid/forged reauth_token floods by real client IP.
        class SecurityScope:
            throttle_scope = 'account_security'
        if not RealIPScopedRateThrottle().allow_request(Request(request), SecurityScope()):
            return HttpResponse('Too many requests. Please try again later.', status=429)
        return reauth_redirect('expired')

    target_user = User.objects.filter(pk=marker['user_id'], is_active=True).first()
    if (
        target_user is None
        or has_usable_password(target_user)
        or not SocialAccount.objects.filter(
            user=target_user, provider='google', uid=marker['expected_sub']
        ).exists()
    ):
        return reauth_redirect('error')

    response = oauth2_login(request)
    if response.status_code != 302:
        return response
    parts = urlsplit(response['Location'])
    state_values = parse_qs(parts.query).get('state', [])
    states = request.session.get('socialaccount_states', {})
    if len(state_values) != 1 or state_values[0] not in states:
        return reauth_redirect('error')

    nonce = secrets.token_urlsafe(32)
    states[state_values[0]][0]['aifriends_nonce'] = nonce
    states[state_values[0]][0]['aifriends_intent'] = 'reauth_set_password'
    states[state_values[0]][0]['aifriends_user_id'] = target_user.id
    states[state_values[0]][0]['aifriends_expected_sub'] = marker['expected_sub']
    states[state_values[0]][0]['aifriends_issued_at'] = time.time()
    request.session['socialaccount_states'] = states
    remember_state_intent(request.session, state_values[0], 'reauth_set_password')

    query = parse_qsl(parts.query, keep_blank_values=True)
    query.append(('nonce', nonce))
    query.append(('prompt', 'select_account'))
    query.append(('max_age', '0'))
    response['Location'] = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
    return response


def google_callback(request):
    intent = pop_state_intent(request)
    request._aifriends_oauth_intent = intent
    try:
        return oauth2_callback(request)
    except Exception as exc:
        # Provider failures may contain credentials; log only the exception type.
        logger.warning(
            'Google OAuth callback could not be completed (intent=%s, error_type=%s)',
            intent,
            type(exc).__name__,
        )
        if request.session.pop(BRIDGE_MARKER, None):
            logout(request)
        return intent_error_redirect(intent, 'error')


def google_bridge(request):
    marker = request.session.pop(BRIDGE_MARKER, None)
    if not isinstance(marker, dict):
        return HttpResponse('Invalid sign-in session.', status=403)
    try:
        if (
            not isinstance(marker.get('issued_at'), (int, float))
            or not 0 <= time.time() - marker['issued_at'] <= 300
            or not request.user.is_authenticated
            or not request.user.is_active
            or not SocialAccount.objects.filter(
                user=request.user, provider='google', uid=marker.get('sub', '')
            ).exists()
        ):
            return HttpResponse('Invalid sign-in session.', status=403)
        refresh = RefreshToken.for_user(request.user)
        response = HttpResponseRedirect('/auth/google/complete' + ('?new=1' if marker.get('new') else ''))
        set_refresh_cookie(response, refresh)
        return response
    finally:
        logout(request)
