from collections.abc import Callable
import logging
import re

_SECRET_PATTERNS: list[tuple[re.Pattern[str], str | Callable[[re.Match[str]], str]]] = [
    # Authorization / Bearer tokens
    (re.compile(r'(?i)(Bearer\s+)([^\s\'",;)}\]]+)'), r'\1[REDACTED]'),
    # Quoted key-value secrets (supports Python dict/JSON keys and spaces inside quotes)
    (
        re.compile(
            r'(?i)\b([A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL)[A-Z0-9_]*)'
            r'([\'"]?\s*[=:]\s*)(\'[^\'\r\n]+\'|"[^"\r\n]+")'
        ),
        lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)[0]}[REDACTED]{m.group(3)[0]}",
    ),
    # Unquoted key-value secrets (e.g. GEMINI_API_KEY=xxx, password: xxx)
    (
        re.compile(
            r'(?i)\b([A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL)[A-Z0-9_]*)'
            r'([\'"]?\s*[=:]\s*)([^\s\'",;)}\]]+)'
        ),
        r'\1\2[REDACTED]',
    ),
    # Standalone Google / Gemini API keys (AIza...)
    (re.compile(r'AIza[0-9A-Za-z_\-]{20,}'), '[REDACTED]'),
    # Sensitive URL query parameters
    (
        re.compile(r'(?i)([?&](?:code|state|token|access_token|refresh_token|key|api_key)=)([^&\s\'"]+)'),
        r'\1[REDACTED]',
    ),
]


def redact_secrets(text: str) -> str:
    """Redact common credentials/tokens/keys from exception messages and tracebacks."""
    if not text:
        return text
    result = text
    for pattern, replacement in _SECRET_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


class RedactOAuthCallback(logging.Filter):
    """Keep OAuth authorization codes out of Django's development request log."""
    def filter(self, record):
        message = record.getMessage()
        if '/accounts/google/login/callback/' in message and '?' in message:
            record.msg = 'Google OAuth callback (query redacted)'
            record.args = ()
        return True
