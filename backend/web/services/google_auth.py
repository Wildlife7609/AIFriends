"""Google sign-in, account linking (connect), and short-lived bridge to JWT (domain & adapter layer)."""
import secrets
import string
import time

from django.conf import settings
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.http import HttpResponseRedirect

from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from allauth.socialaccount.models import SocialAccount
from web.services.auth_methods import has_usable_password

BRIDGE_MARKER = 'aifriends_google_bridge'
CONNECT_INTENT_MARKER = 'aifriends_google_connect_intent'
REAUTH_INTENT_MARKER = 'aifriends_google_reauth_intent'
REAUTH_VERIFIED_MARKER = 'aifriends_google_reauth_verified'
OAUTH_INTENT_MAP_KEY = 'aifriends_oauth_intents'

INTENT_TTL_SECONDS = 120
OAUTH_STATE_TTL_SECONDS = 300
REAUTH_VERIFIED_TTL_SECONDS = 300
REAUTH_AUTH_TIME_MIN_SKEW_SECONDS = -30
REAUTH_AUTH_TIME_MAX_AGE_SECONDS = 120
MAX_TRACKED_INTENTS = 10


def clear_auth_flow_session_markers(session):
    """Remove any pending connect/reauth/OAuth flow markers from Django session."""
    if session is None:
        return
    for key in (
        CONNECT_INTENT_MARKER,
        REAUTH_INTENT_MARKER,
        REAUTH_VERIFIED_MARKER,
        BRIDGE_MARKER,
        OAUTH_INTENT_MAP_KEY,
        'socialaccount_states',
    ):
        session.pop(key, None)


def safe_compare_digest(a, b) -> bool:
    return (
        isinstance(a, str)
        and isinstance(b, str)
        and secrets.compare_digest(a.encode('utf-8'), b.encode('utf-8'))
    )


def _google_username():
    return 'google_' + ''.join(secrets.choice(string.ascii_lowercase) for _ in range(10))


def error_redirect(code):
    return HttpResponseRedirect('/login?error=' + code)


def connect_redirect(code):
    return HttpResponseRedirect(f'/profile?google_connect={code}#security')


def reauth_redirect(code):
    return HttpResponseRedirect(f'/profile?google_reauth={code}#security')


def intent_error_redirect(intent, code='error'):
    if intent == 'connect':
        return connect_redirect(code)
    if intent == 'reauth_set_password':
        return reauth_redirect(code)
    return error_redirect(code if code.startswith('google_') else f'google_{code}')


def has_valid_reauth_set_password(session, user) -> bool:
    """Return True when `session` holds a fresh, user-bound Google Re-Auth marker for `set_password`."""
    if session is None or user is None or not getattr(user, 'is_authenticated', False) or not getattr(user, 'is_active', False):
        return False
    if has_usable_password(user):
        return False
    marker = session.get(REAUTH_VERIFIED_MARKER)
    if not isinstance(marker, dict):
        return False
    marker_user_id = marker.get('user_id')
    if not isinstance(marker_user_id, int) or isinstance(marker_user_id, bool) or marker_user_id != user.id:
        return False
    if marker.get('purpose') != 'set_password':
        return False
    sub = marker.get('sub')
    if not isinstance(sub, str) or not sub:
        return False
    verified_at = marker.get('verified_at')
    if not isinstance(verified_at, (int, float)) or isinstance(verified_at, bool):
        return False
    if not 0 <= time.time() - verified_at <= REAUTH_VERIFIED_TTL_SECONDS:
        return False
    return SocialAccount.objects.filter(user=user, provider='google', uid=sub).exists()


def remember_state_intent(session, state_id, intent):
    intents = dict(session.get(OAUTH_INTENT_MAP_KEY, {}))
    intents[state_id] = intent
    while len(intents) > MAX_TRACKED_INTENTS:
        intents.pop(next(iter(intents)))
    session[OAUTH_INTENT_MAP_KEY] = intents


def pop_state_intent(request):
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
        raise ImmediateHttpResponse(connect_redirect('expired'))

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
        raise ImmediateHttpResponse(connect_redirect('error'))

    result_code = 'error'
    with transaction.atomic():
        target_user = User.objects.select_for_update().filter(pk=target_user_id, is_active=True).first()
        if target_user is None:
            result_code = 'error'
        elif not safe_compare_digest(target_user.get_session_auth_hash(), expected_pw_hash):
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

    raise ImmediateHttpResponse(connect_redirect(result_code))


def _handle_reauth_callback(request, sociallogin):
    issued_at = sociallogin.state.get('aifriends_issued_at')
    if not isinstance(issued_at, (int, float)) or not 0 <= time.time() - issued_at <= OAUTH_STATE_TTL_SECONDS:
        raise ImmediateHttpResponse(reauth_redirect('expired'))

    # Callback arrives without a Django login session (request.user is anonymous).
    # The ONLY trusted identity source is the server-side `aifriends_user_id` & `aifriends_expected_sub`.
    target_user_id = sociallogin.state.get('aifriends_user_id')
    expected_sub = sociallogin.state.get('aifriends_expected_sub')
    if (
        not isinstance(target_user_id, int)
        or isinstance(target_user_id, bool)
        or not isinstance(expected_sub, str)
        or not expected_sub
    ):
        raise ImmediateHttpResponse(reauth_redirect('error'))

    if not safe_compare_digest(sociallogin.account.uid, expected_sub):
        raise ImmediateHttpResponse(reauth_redirect('mismatch'))

    auth_time = sociallogin.account.extra_data.get('auth_time')
    if (
        not isinstance(auth_time, (int, float))
        or isinstance(auth_time, bool)
        or not (REAUTH_AUTH_TIME_MIN_SKEW_SECONDS <= time.time() - auth_time <= REAUTH_AUTH_TIME_MAX_AGE_SECONDS)
    ):
        raise ImmediateHttpResponse(reauth_redirect('expired'))

    target_user = User.objects.filter(pk=target_user_id, is_active=True).first()
    if (
        target_user is None
        or has_usable_password(target_user)
        or not SocialAccount.objects.filter(user=target_user, provider='google', uid=expected_sub).exists()
    ):
        raise ImmediateHttpResponse(reauth_redirect('error'))

    request.session[REAUTH_VERIFIED_MARKER] = {
        'user_id': target_user.id,
        'sub': expected_sub,
        'purpose': 'set_password',
        'verified_at': time.time(),
    }
    raise ImmediateHttpResponse(reauth_redirect('verified'))


class GoogleSocialAdapter(DefaultSocialAccountAdapter):
    def pre_social_login(self, request, sociallogin):
        intent = sociallogin.state.get('aifriends_intent', 'login')
        if sociallogin.state.get('process') not in (None, 'login'):
            raise ImmediateHttpResponse(intent_error_redirect(intent, 'error'))

        expected_nonce = sociallogin.state.get('aifriends_nonce')
        actual_nonce = sociallogin.account.extra_data.get('nonce')
        if (
            not isinstance(expected_nonce, str)
            or not isinstance(actual_nonce, str)
            or not safe_compare_digest(expected_nonce, actual_nonce)
        ):
            raise ImmediateHttpResponse(intent_error_redirect(intent, 'error'))

        if intent == 'connect':
            _handle_connect_callback(sociallogin)
            return

        if intent == 'reauth_set_password':
            _handle_reauth_callback(request, sociallogin)
            return

        if intent != 'login':
            raise ImmediateHttpResponse(error_redirect('google_error'))

        if sociallogin.is_existing and not sociallogin.user.is_active:
            raise ImmediateHttpResponse(error_redirect('google_error'))
        if not sociallogin.is_existing and not settings.ALLOW_REGISTRATION:
            raise ImmediateHttpResponse(error_redirect('signup_closed'))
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
        if intent in ('connect', 'reauth_set_password'):
            if extra_context and 'state_id' in extra_context:
                code = 'expired'
            elif str(error).lower() == 'cancelled':
                code = 'cancelled'
            else:
                code = 'error'
            raise ImmediateHttpResponse(intent_error_redirect(intent, code))

        if extra_context and 'state_id' in extra_context:
            code = 'google_state_invalid'
        elif str(error).lower() == 'cancelled':
            code = 'google_cancelled'
        else:
            code = 'google_error'
        raise ImmediateHttpResponse(error_redirect(code))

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
