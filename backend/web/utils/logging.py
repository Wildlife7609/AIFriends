import logging


class RedactOAuthCallback(logging.Filter):
    """Keep OAuth authorization codes out of Django's development request log."""
    def filter(self, record):
        message = record.getMessage()
        if '/accounts/google/login/callback/' in message and '?' in message:
            record.msg = 'Google OAuth callback (query redacted)'
            record.args = ()
        return True
