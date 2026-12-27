"""Authentication methods abstraction for User Identity + multiple sign-in methods."""
from django.conf import settings
from django.contrib.auth.password_validation import validate_password as django_validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from allauth.socialaccount.models import SocialAccount
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from web.utils.errors import BadRequestError

SUPPORTED_OAUTH_PROVIDERS = ('google',)
PASSWORD_MAX_LENGTH = 128
PASSWORD_VERIFY_MAX_LENGTH = 1024


def is_provider_enabled(provider: str) -> bool:
    if provider == 'google':
        return bool(settings.GOOGLE_LOGIN_ENABLED)
    return False


def get_enabled_oauth_providers() -> tuple[str, ...]:
    return tuple(p for p in SUPPORTED_OAUTH_PROVIDERS if is_provider_enabled(p))


def get_google_account(user):
    """Return the user's primary linked Google SocialAccount (at most one by business rule)."""
    return (
        SocialAccount.objects
        .filter(user=user, provider='google')
        .order_by('id')
        .first()
    )


def has_usable_password(user) -> bool:
    """Return True only when the user has a non-empty usable password hash."""
    return bool(user.password) and user.has_usable_password()


def check_password_bounded(user, raw_password) -> bool:
    """Verify `raw_password` against `user`, rejecting leading/trailing whitespace and oversized inputs before PBKDF2."""
    return (
        isinstance(raw_password, str)
        and 0 < len(raw_password) <= PASSWORD_VERIFY_MAX_LENGTH
        and raw_password == raw_password.strip()
        and has_usable_password(user)
        and user.check_password(raw_password)
    )


def get_auth_methods(user) -> dict:
    """Return the user's authentication methods summary (for authenticated self only)."""
    google_account = get_google_account(user)
    google_email = None
    if google_account is not None and isinstance(google_account.extra_data, dict):
        raw_email = google_account.extra_data.get('email')
        if isinstance(raw_email, str) and raw_email.strip():
            google_email = raw_email.strip()

    return {
        'password': has_usable_password(user),
        'google': {
            'enabled': is_provider_enabled('google'),
            'connected': google_account is not None,
            'email': google_email,
        },
    }


def count_usable_auth_methods(user, exclude_provider: str | None = None) -> int:
    """
    Count currently usable sign-in methods for `user`.
    Counts usable password plus distinct linked OAuth providers that are currently enabled.
    """
    count = 1 if has_usable_password(user) else 0
    enabled_providers = [
        p for p in get_enabled_oauth_providers()
        if p != exclude_provider
    ]
    if enabled_providers:
        count += (
            SocialAccount.objects
            .filter(user=user, provider__in=enabled_providers)
            .values('provider')
            .distinct()
            .count()
        )
    return count


def can_disconnect_provider(user, provider: str) -> bool:
    """
    Core invariant: an account must always retain at least one usable sign-in method
    after disconnecting `provider`.
    """
    return count_usable_auth_methods(user, exclude_provider=provider) >= 1


def revoke_all_and_reissue_tokens(user) -> RefreshToken:
    """
    Blacklist all unexpired OutstandingTokens for `user`, then issue a fresh RefreshToken.
    Must be called inside `transaction.atomic()` after the primary credential mutation.
    """
    unexpired_tokens = list(
        OutstandingToken.objects.filter(
            user=user,
            expires_at__gt=timezone.now(),
        )
    )
    if unexpired_tokens:
        BlacklistedToken.objects.bulk_create(
            [BlacklistedToken(token=token) for token in unexpired_tokens],
            ignore_conflicts=True,
        )
    return RefreshToken.for_user(user)


def validate_new_password(password, *, user=None, field: str = 'password') -> None:
    """
    Enforce the unified password policy across registration, password change, and initial password setup:
    - Non-empty and not whitespace-only
    - No leading or trailing whitespace (internal spaces are preserved for passphrases)
    - Maximum 128 characters (PBKDF2 DoS protection)
    - Django AUTH_PASSWORD_VALIDATORS (min 8 chars, common password, numeric, user similarity)
    """
    if not isinstance(password, str) or not password or not password.strip():
        msg = 'Please enter a password.'
        raise BadRequestError(msg, details={field: [msg]})
    if password != password.strip():
        msg = 'Password cannot start or end with spaces.'
        raise BadRequestError(msg, details={field: [msg]})
    if len(password) > PASSWORD_MAX_LENGTH:
        msg = f'The password must be at most {PASSWORD_MAX_LENGTH} characters long.'
        raise BadRequestError(msg, details={field: [msg]})
    try:
        django_validate_password(password, user=user)
    except DjangoValidationError as exc:
        messages = list(exc.messages)
        raise BadRequestError(messages[0], details={field: messages})


def set_refresh_cookie(response, refresh_token) -> None:
    """Attach the HttpOnly JWT refresh_token cookie with uniform security attributes."""
    response.set_cookie(
        key='refresh_token',
        value=str(refresh_token),
        httponly=True,
        samesite='Lax',
        secure=not settings.DEBUG,  # 生产环境仅通过 HTTPS 发送
        max_age=86400 * 7,
    )


def build_user_auth_payload(user, access_token=None) -> dict:
    """Assemble the standard authenticated user payload (profile + auth methods)."""
    data = {
        # pyrefly: ignore [missing-attribute]
        **user.userprofile.to_dict(),
        'has_usable_password': has_usable_password(user),
        'auth_methods': get_auth_methods(user),
    }
    if access_token is not None:
        data['access_token'] = str(access_token)
    return data
