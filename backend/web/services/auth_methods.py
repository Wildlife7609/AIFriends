"""Authentication methods abstraction for User Identity + multiple sign-in methods."""
from django.conf import settings
from allauth.socialaccount.models import SocialAccount

SUPPORTED_OAUTH_PROVIDERS = ('google',)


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
