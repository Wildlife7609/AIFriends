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

BRIDGE_MARKER = 'aifriends_google_bridge'
CONNECT_INTENT_MARKER = 'aifriends_google_connect_intent'
OAUTH_INTENT_MAP_KEY = 'aifriends_oauth_intents'

INTENT_TTL_SECONDS = 120
OAUTH_STATE_TTL_SECONDS = 300
MAX_TRACKED_INTENTS = 10


def clear_auth_flow_session_markers(session):
    """Remove any pending connect/OAuth flow markers from Django session."""
    for key in (
        CONNECT_INTENT_MARKER,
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


class GoogleSocialAdapter(DefaultSocialAccountAdapter):
    def pre_social_login(self, request, sociallogin):
        intent = sociallogin.state.get('aifriends_intent', 'login')
        if sociallogin.state.get('process') not in (None, 'login'):
            raise ImmediateHttpResponse(connect_redirect('error') if intent == 'connect' else error_redirect('google_error'))

        expected_nonce = sociallogin.state.get('aifriends_nonce')
        actual_nonce = sociallogin.account.extra_data.get('nonce')
        if (
            not isinstance(expected_nonce, str)
            or not isinstance(actual_nonce, str)
            or not safe_compare_digest(expected_nonce, actual_nonce)
        ):
            raise ImmediateHttpResponse(connect_redirect('error') if intent == 'connect' else error_redirect('google_error'))

        if intent == 'connect':
            _handle_connect_callback(sociallogin)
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
        if intent == 'connect':
            if extra_context and 'state_id' in extra_context:
                code = 'expired'
            elif str(error).lower() == 'cancelled':
                code = 'cancelled'
            else:
                code = 'error'
            raise ImmediateHttpResponse(connect_redirect(code))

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
