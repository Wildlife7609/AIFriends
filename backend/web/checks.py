from cryptography.fernet import Fernet
from django.conf import settings
from django.core.checks import Error, register


@register()
def check_gemini_key_encryption_key(app_configs, **kwargs):
    """User Gemini keys can't be saved or read without a valid encryption key."""
    key = getattr(settings, 'GEMINI_KEY_ENCRYPTION_KEY', '')
    hint = (
        "Generate one with: python -c \"from cryptography.fernet import Fernet; "
        "print(Fernet.generate_key().decode())\" and set GEMINI_KEY_ENCRYPTION_KEY in backend/.env."
    )
    if not key:
        return [Error("GEMINI_KEY_ENCRYPTION_KEY is not set.", hint=hint, id='web.E001')]
    try:
        Fernet(key)
    except (ValueError, TypeError):
        return [Error("GEMINI_KEY_ENCRYPTION_KEY is not a valid Fernet key.", hint=hint, id='web.E002')]
    return []
