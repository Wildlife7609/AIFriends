"""Google sign-in, account linking (connect), and short-lived bridge to JWT."""
import secrets
import string
import time
import logging
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit, urlunsplit

from django.conf import settings
from django.contrib.auth import logout
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.http import HttpResponse, HttpResponseRedirect
from django.middleware.csrf import get_token
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST
from django.views.decorators.cache import never_cache
from django.utils.decorators import method_decorator
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from allauth.socialaccount.models import SocialAccount
from allauth.socialaccount.providers.google.views import oauth2_callback, oauth2_login
from web.utils.throttling import RealIPScopedRateThrottle

BRIDGE_MARKER = 'aifriends_google_bridge'
CONNECT_INTENT_MARKER = 'aifriends_google_connect_intent'
REAUTH_INTENT_MARKER = 'aifriends_google_reauth_intent'
REAUTH_VERIFIED_MARKER = 'aifriends_google_reauth_verified'
OAUTH_INTENT_MAP_KEY = 'aifriends_oauth_intents'

INTENT_TTL_SECONDS = 120
OAUTH_STATE_TTL_SECONDS = 300
MAX_TRACKED_INTENTS = 10

logger = logging.getLogger(__name__)


def clear_auth_flow_session_markers(session):
    """Remove any pending connect/reauth/OAuth flow markers from Django session."""
    for key in (
        CONNECT_INTENT_MARKER,
        REAUTH_INTENT_MARKER,
        REAUTH_VERIFIED_MARKER,
        BRIDGE_MARKER,
        OAUTH_INTENT_MAP_KEY,
        'socialaccount_states',
    ):
        session.pop(key, None)


def _safe_compare_digest(a, b) -> bool:
    return (
        isinstance(a, str)
        and isinstance(b, str)
        and secrets.compare_digest(a.encode('utf-8'), b.encode('utf-8'))
    )


def _google_username():
    return 'google_' + ''.join(secrets.choice(string.ascii_lowercase) for _ in range(10))


def _error(code):
    return HttpResponseRedirect('/login?error=' + code)


def _connect_redirect(code):
    return HttpResponseRedirect(f'/profile?google_connect={code}#security')


def _remember_state_intent(session, state_id, intent):
    intents = dict(session.get(OAUTH_INTENT_MAP_KEY, {}))
    intents[state_id] = intent
    while len(intents) > MAX_TRACKED_INTENTS:
        intents.pop(next(iter(intents)))
    session[OAUTH_INTENT_MAP_KEY] = intents


def _pop_state_intent(request):
    state_id = request.GET.get('state')
    if not state_id:
        return 'login'
    states = request.session.get('socialaccount_states', {})
    state_entry = states.get(state_id)
    intent_from_state = None
    if isinstance(state_entry, (list, tuple)) and state_entry and isinstance(state_entry[0], dict):
        intent_from_state = state_entry[0].get('aifriends_intent')

    intents = dict(request.session.get(OAUTH_INTENT_MAP_KEY, {}))
    intent_from_map = intents.pop(state_id, None)
    if intent_from_map is not None:
        request.session[OAUTH_INTENT_MAP_KEY] = intents

    return intent_from_state or intent_from_map or 'login'


def _handle_connect_callback(sociallogin):
    issued_at = sociallogin.state.get('aifriends_issued_at')
    if not isinstance(issued_at, (int, float)) or not 0 <= time.time() - issued_at <= OAUTH_STATE_TTL_SECONDS:
        raise ImmediateHttpResponse(_connect_redirect('expired'))

    # Callback arrives without a Django login session (request.user is anonymous).
    # The ONLY trusted identity source is the server-side `aifriends_user_id` bound to OAuth state.
    target_user_id = sociallogin.state.get('aifriends_user_id')
    expected_pw_hash = sociallogin.state.get('aifriends_pw_hash')
    if (
        not isinstance(target_user_id, int)
        or isinstance(target_user_id, bool)
        or not isinstance(expected_pw_hash, str)
        or not expected_pw_hash
    ):
        raise ImmediateHttpResponse(_connect_redirect('error'))

    result_code = 'error'
    with transaction.atomic():
        target_user = User.objects.select_for_update().filter(pk=target_user_id, is_active=True).first()
        if target_user is None:
            result_code = 'error'
        elif not _safe_compare_digest(target_user.get_session_auth_hash(), expected_pw_hash):
            result_code = 'expired'
        else:
            existing = SocialAccount.objects.filter(provider='google', uid=sociallogin.account.uid).first()
            if existing is not None:
                result_code = 'already_connected' if existing.user_id == target_user.id else 'already_linked'
            elif SocialAccount.objects.filter(user=target_user, provider='google').exists():
                result_code = 'already_has_google'
            else:
                try:
                    with transaction.atomic():
                        sociallogin.account.pk = None
                        sociallogin.account.user = target_user
                        sociallogin.account.save(force_insert=True)
                    result_code = 'success'
                except IntegrityError:
                    existing = SocialAccount.objects.filter(provider='google', uid=sociallogin.account.uid).first()
                    if existing is not None:
                        result_code = 'already_connected' if existing.user_id == target_user.id else 'already_linked'
                    elif SocialAccount.objects.filter(user=target_user, provider='google').exists():
                        result_code = 'already_has_google'
                    else:
                        result_code = 'error'

    raise ImmediateHttpResponse(_connect_redirect(result_code))


class GoogleSocialAdapter(DefaultSocialAccountAdapter):
    def pre_social_login(self, request, sociallogin):
        intent = sociallogin.state.get('aifriends_intent', 'login')
        if sociallogin.state.get('process') not in (None, 'login'):
            raise ImmediateHttpResponse(_connect_redirect('error') if intent == 'connect' else _error('google_error'))

        expected_nonce = sociallogin.state.get('aifriends_nonce')
        actual_nonce = sociallogin.account.extra_data.get('nonce')
        if (
            not isinstance(expected_nonce, str)
            or not isinstance(actual_nonce, str)
            or not _safe_compare_digest(expected_nonce, actual_nonce)
        ):
            raise ImmediateHttpResponse(_connect_redirect('error') if intent == 'connect' else _error('google_error'))

        if intent == 'connect':
            _handle_connect_callback(sociallogin)
            return

        if intent != 'login':
            raise ImmediateHttpResponse(_error('google_error'))

        if sociallogin.is_existing and not sociallogin.user.is_active:
            raise ImmediateHttpResponse(_error('google_error'))
        if not sociallogin.is_existing and not settings.ALLOW_REGISTRATION:
            raise ImmediateHttpResponse(_error('signup_closed'))
        request.session[BRIDGE_MARKER] = {
            'sub': sociallogin.account.uid,
            'new': not sociallogin.is_existing,
            'issued_at': time.time(),
        }
        # Do not allow a caller-controlled `next` to skip the bridge or leak the session.
        sociallogin.state['next'] = '/api/user/account/google/bridge/'

    def on_authentication_error(self, request, provider, error=None, exception=None, extra_context=None):
        request.session.pop(BRIDGE_MARKER, None)
        intent = getattr(request, '_aifriends_oauth_intent', 'login')
        if intent == 'connect':
            if extra_context and 'state_id' in extra_context:
                code = 'expired'
            elif str(error).lower() == 'cancelled':
                code = 'cancelled'
            else:
                code = 'error'
            raise ImmediateHttpResponse(_connect_redirect(code))

        if extra_context and 'state_id' in extra_context:
            code = 'google_state_invalid'
        elif str(error).lower() == 'cancelled':
            code = 'google_cancelled'
        else:
            code = 'google_error'
        raise ImmediateHttpResponse(_error(code))

    def save_user(self, request, sociallogin, form=None):
        # Unique usernames come from the database; retry collisions inside savepoints.
        for _ in range(10):
            sociallogin.user.username = _google_username()
            try:
                with transaction.atomic():
                    return super().save_user(request, sociallogin, form)
            except IntegrityError:
                if (
                    SocialAccount.objects.filter(provider='google', uid=sociallogin.account.uid).exists()
                    or not User.objects.filter(username=sociallogin.user.username).exists()
                ):
                    raise
                sociallogin.user.pk = None
                sociallogin.account.pk = None
        raise IntegrityError('Could not allocate a unique username')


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
            return Response({'result': False, 'msg': 'Google sign-in is currently unavailable.'}, status=400)

        user = request.user
        if SocialAccount.objects.filter(user=user, provider='google').exists():
            return Response({'result': False, 'msg': 'Your account is already connected to a Google account.'}, status=400)

        if not user.has_usable_password():
            return Response(
                {'result': False, 'msg': 'A password is required to verify your identity before connecting Google.'},
                status=400,
            )

        password = request.data.get('password', '')
        if not isinstance(password, str) or not password or not user.check_password(password):
            return Response({'result': False, 'msg': 'Incorrect password.'}, status=400)

        connect_token = secrets.token_urlsafe(32)
        request._request.session[CONNECT_INTENT_MARKER] = {
            'user_id': user.id,
            'pw_hash': user.get_session_auth_hash(),
            'token': connect_token,
            'issued_at': time.time(),
        }
        return Response({
            'result': True,
            'msg': 'Ready to connect Google.',
            'data': {
                'csrf_token': get_token(request._request),
                'connect_token': connect_token,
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
        return _error('google_error')
    # Bind a fresh OIDC nonce to this particular allauth state, including in
    # parallel tabs, and validate the returned ID token's claim in the adapter.
    nonce = secrets.token_urlsafe(32)
    states[state_values[0]][0]['aifriends_nonce'] = nonce
    states[state_values[0]][0]['aifriends_intent'] = 'login'
    request.session['socialaccount_states'] = states
    _remember_state_intent(request.session, state_values[0], 'login')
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
        and _safe_compare_digest(marker['token'], connect_token)
    )
    if not valid_marker:
        # Rate-limit invalid/forged connect_token floods by real client IP.
        class SecurityScope:
            throttle_scope = 'account_security'
        if not RealIPScopedRateThrottle().allow_request(Request(request), SecurityScope()):
            return HttpResponse('Too many requests. Please try again later.', status=429)
        return _connect_redirect('expired')

    target_user = User.objects.filter(pk=marker['user_id'], is_active=True).first()
    if target_user is None:
        return _connect_redirect('error')

    marker_pw_hash = marker.get('pw_hash')
    if not _safe_compare_digest(target_user.get_session_auth_hash(), marker_pw_hash):
        return _connect_redirect('expired')

    response = oauth2_login(request)
    if response.status_code != 302:
        return response
    parts = urlsplit(response['Location'])
    state_values = parse_qs(parts.query).get('state', [])
    states = request.session.get('socialaccount_states', {})
    if len(state_values) != 1 or state_values[0] not in states:
        return _connect_redirect('error')

    nonce = secrets.token_urlsafe(32)
    states[state_values[0]][0]['aifriends_nonce'] = nonce
    states[state_values[0]][0]['aifriends_intent'] = 'connect'
    states[state_values[0]][0]['aifriends_user_id'] = target_user.id
    states[state_values[0]][0]['aifriends_pw_hash'] = marker_pw_hash
    states[state_values[0]][0]['aifriends_issued_at'] = time.time()
    request.session['socialaccount_states'] = states
    _remember_state_intent(request.session, state_values[0], 'connect')

    query = parse_qsl(parts.query, keep_blank_values=True)
    query.append(('nonce', nonce))
    query.append(('prompt', 'select_account'))
    response['Location'] = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
    return response


def google_callback(request):
    intent = _pop_state_intent(request)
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
        return _connect_redirect('error') if intent == 'connect' else _error('google_error')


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
        response.set_cookie(
            'refresh_token',
            str(refresh),
            httponly=True,
            samesite='Lax',
            secure=not settings.DEBUG,
            max_age=86400 * 7,
        )
        return response
    finally:
        logout(request)
