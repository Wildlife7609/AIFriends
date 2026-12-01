"""Google sign-in and its short-lived bridge to the existing JWT session."""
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
from rest_framework.permissions import AllowAny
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
logger = logging.getLogger(__name__)


def _google_username():
    return 'google_' + ''.join(secrets.choice(string.ascii_lowercase) for _ in range(10))


def _error(code):
    return HttpResponseRedirect('/login?error=' + code)


class GoogleSocialAdapter(DefaultSocialAccountAdapter):
    def pre_social_login(self, request, sociallogin):
        # Connecting is deliberately not part of M1.
        if sociallogin.state.get('process') not in (None, 'login'):
            raise ImmediateHttpResponse(_error('google_error'))
        expected_nonce = sociallogin.state.get('aifriends_nonce')
        actual_nonce = sociallogin.account.extra_data.get('nonce')
        if not isinstance(expected_nonce, str) or not isinstance(actual_nonce, str) or not secrets.compare_digest(expected_nonce, actual_nonce):
            raise ImmediateHttpResponse(_error('google_error'))
        if sociallogin.is_existing and not sociallogin.user.is_active:
            raise ImmediateHttpResponse(_error('google_error'))
        if not sociallogin.is_existing and not settings.ALLOW_REGISTRATION:
            raise ImmediateHttpResponse(_error('signup_closed'))
        request.session[BRIDGE_MARKER] = {'sub': sociallogin.account.uid, 'new': not sociallogin.is_existing,
                                          'issued_at': time.time()}
        # Do not allow a caller-controlled `next` to skip the bridge or leak the session.
        sociallogin.state['next'] = '/api/user/account/google/bridge/'

    def on_authentication_error(self, request, provider, error=None, exception=None, extra_context=None):
        request.session.pop(BRIDGE_MARKER, None)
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
                if SocialAccount.objects.filter(provider='google', uid=sociallogin.account.uid).exists():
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
    request.session['socialaccount_states'] = states
    query = parse_qsl(parts.query, keep_blank_values=True)
    query.append(('nonce', nonce))
    response['Location'] = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
    return response


def google_callback(request):
    try:
        return oauth2_callback(request)
    except Exception:
        # Provider failures may contain credentials; do not log their content.
        logger.warning('Google sign-in callback could not be completed')
        if request.session.pop(BRIDGE_MARKER, None):
            logout(request)
        return _error('google_error')


def google_bridge(request):
    marker = request.session.pop(BRIDGE_MARKER, None)
    if not isinstance(marker, dict):
        return HttpResponse('Invalid sign-in session.', status=403)
    try:
        if (not isinstance(marker.get('issued_at'), (int, float)) or
            not 0 <= time.time() - marker['issued_at'] <= 300 or
            not request.user.is_authenticated or not request.user.is_active or not SocialAccount.objects.filter(
            user=request.user, provider='google', uid=marker.get('sub', '')
        ).exists()):
            return HttpResponse('Invalid sign-in session.', status=403)
        refresh = RefreshToken.for_user(request.user)
        response = HttpResponseRedirect('/auth/google/complete' + ('?new=1' if marker.get('new') else ''))
        response.set_cookie('refresh_token', str(refresh), httponly=True, samesite='Lax',
                            secure=not settings.DEBUG, max_age=86400 * 7)
        return response
    finally:
        logout(request)
