"""
Per-user Gemini API keys (bring your own key).

Every AI request runs with the key of the user it is made for. Keys are stored
encrypted with GEMINI_KEY_ENCRYPTION_KEY and are never returned to the frontend.
"""
from contextlib import contextmanager
import logging

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types

from web.models.user import UserGeminiKey
from web.utils.errors import AppError, ErrorCode

logger = logging.getLogger('django')

SETUP_HINT = "Add your Gemini API key in Profile → Gemini API Key."

# 单次 Gemini 请求最长等待时间。gunicorn 多线程模式不会强制结束慢请求，
# 没有超时的话，卡住的调用会一直占用线程。
GEMINI_TIMEOUT_SECONDS = 60
GEMINI_MAX_RETRIES = 2


def gemini_client(api_key: str, timeout_seconds: int = GEMINI_TIMEOUT_SECONDS) -> genai.Client:
    """Create a Gemini client for one user's key. Keep it in a variable before calling .models."""
    return genai.Client(api_key=api_key, http_options=genai_types.HttpOptions(timeout=timeout_seconds * 1000))


class GeminiKeyError(AppError):
    """A problem with the user's Gemini key, with a stable code the frontend can react to."""

    CODE_STATUS_MAP: dict[str, int] = {
        ErrorCode.GEMINI_KEY_MISSING: 400,
        ErrorCode.GEMINI_KEY_INVALID: 400,
        ErrorCode.GEMINI_KEY_FORBIDDEN: 400,
        ErrorCode.GEMINI_QUOTA_EXCEEDED: 429,
        ErrorCode.GEMINI_PAID_REQUIRED: 402,
        ErrorCode.GEMINI_SEARCH_UNAVAILABLE: 402,
        ErrorCode.GEMINI_KEY_UNVERIFIED: 502,
        ErrorCode.SERVICE_UNAVAILABLE: 503,
    }

    def __init__(self, msg: str, code: ErrorCode, status: int | None = None):
        super().__init__(msg, code)
        self.status_code = status if status is not None else self.CODE_STATUS_MAP.get(code, 400)

    @property
    def status(self) -> int:
        return self.status_code


def key_missing() -> GeminiKeyError:
    return GeminiKeyError(f"AI features need your own Gemini API key. {SETUP_HINT}", ErrorCode.GEMINI_KEY_MISSING)


def key_invalid() -> GeminiKeyError:
    return GeminiKeyError(
        "Your Gemini API key is invalid or has been revoked. Please update it in Profile → Gemini API Key.",
        ErrorCode.GEMINI_KEY_INVALID,
    )


def key_forbidden() -> GeminiKeyError:
    return GeminiKeyError(
        "Your Gemini API key is not allowed to make this request. Check its API restrictions in Google Cloud Console.",
        ErrorCode.GEMINI_KEY_FORBIDDEN,
    )


def quota_exceeded() -> GeminiKeyError:
    return GeminiKeyError(
        "Your Gemini API key has reached its rate limit or quota. Try again later, or check your usage in Google AI Studio.",
        ErrorCode.GEMINI_QUOTA_EXCEEDED,
        status=429,
    )


def paid_required() -> GeminiKeyError:
    return GeminiKeyError(
        "Photos need a Gemini API key with billing enabled — Google's free tier doesn't include image generation.",
        ErrorCode.GEMINI_PAID_REQUIRED,
        status=402,
    )


def service_unavailable() -> GeminiKeyError:
    # Google 服务器自身的临时错误（如 503 high demand），与用户的 Key 无关，所以 code 不以 gemini_ 开头，
    # 前端不会提示用户去更新 Key
    return GeminiKeyError(
        "Google's Gemini service is busy right now. Please try again in a moment.",
        ErrorCode.SERVICE_UNAVAILABLE,
        status=503,
    )


def search_unavailable() -> GeminiKeyError:
    # Google 对此只返回笼统的 429，无法区分"免费版不提供"和"付费额度用完"，所以两种原因都说明
    return GeminiKeyError(
        "Web search isn't available with your Gemini API key — Google's free tier doesn't include it, "
        "or your search quota is used up. This reply was answered without searching, and web search "
        "has been turned off for this chat.",
        ErrorCode.GEMINI_SEARCH_UNAVAILABLE,
        status=402,
    )


def _is_free_tier_unavailable(text: str) -> bool:
    # 免费版不提供某个模型时，Google 返回 429，并注明 free_tier 的额度为 0（等多久都不会成功）
    return 'free_tier' in text and 'limit: 0' in text


def _fernet() -> Fernet:
    return Fernet(settings.GEMINI_KEY_ENCRYPTION_KEY)


def encrypt_key(raw_key: str) -> str:
    return _fernet().encrypt(raw_key.encode()).decode()


def decrypt_key(encrypted_key: str) -> str:
    return _fernet().decrypt(encrypted_key.encode()).decode()


def get_user_gemini_key(user) -> str:
    """Return the user's decrypted Gemini key, or raise GeminiKeyError if it is unusable."""
    record = UserGeminiKey.objects.filter(user_id=user.id).first()
    if not record:
        raise key_missing()
    try:
        return decrypt_key(record.encrypted_key)
    except InvalidToken:
        # GEMINI_KEY_ENCRYPTION_KEY changed since the key was saved
        logger.error("Could not decrypt Gemini key for user %s", user.id)
        raise GeminiKeyError(
            "Your saved Gemini API key can no longer be read. Please enter it again in Profile → Gemini API Key.",
            ErrorCode.GEMINI_KEY_INVALID,
        )


def save_user_gemini_key(user, raw_key: str) -> UserGeminiKey:
    record, _ = UserGeminiKey.objects.update_or_create(
        user=user,
        defaults={'encrypted_key': encrypt_key(raw_key), 'key_hint': raw_key[-4:]},
    )
    return record


def delete_user_gemini_key(user) -> None:
    UserGeminiKey.objects.filter(user_id=user.id).delete()


def classify_gemini_error(exc: BaseException) -> GeminiKeyError | None:
    """
    Map an exception raised while calling Gemini to a user-facing key error.
    Returns None when the failure is not caused by the user's key or quota.
    LangChain wraps SDK errors, so the whole exception chain is inspected.
    """
    seen = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, genai_errors.APIError):
            text = f"{current.status} {current.message}"
            if current.code and current.code >= 500:
                return service_unavailable()
            if current.code == 429:
                return paid_required() if _is_free_tier_unavailable(text) else quota_exceeded()
            if current.code == 400 and ('API_KEY_INVALID' in str(current.details) or 'API key not valid' in text):
                return key_invalid()
            if current.code == 401:
                return key_invalid()
            if current.code == 403:
                return key_forbidden()
        current = current.__cause__ or current.__context__

    text = str(exc)
    if 'API_KEY_INVALID' in text or 'API key not valid' in text or 'API key expired' in text:
        return key_invalid()
    if 'RESOURCE_EXHAUSTED' in text:
        return paid_required() if _is_free_tier_unavailable(text) else quota_exceeded()
    if 'PERMISSION_DENIED' in text:
        return key_forbidden()
    return None


@contextmanager
def translate_gemini_errors():
    """Translate Gemini SDK failures into GeminiKeyError; let unrelated errors propagate to the global handler."""
    try:
        yield
    except GeminiKeyError:
        raise
    except Exception as exc:
        key_error = classify_gemini_error(exc)
        if key_error is not None:
            raise key_error from exc
        raise


def validate_gemini_key(raw_key: str) -> None:
    """Check the key with a free API call (listing models). Raises GeminiKeyError if it does not work."""
    client = gemini_client(raw_key, timeout_seconds=15)
    try:
        next(iter(client.models.list(config={'page_size': 1})), None)
    except Exception as e:
        error = classify_gemini_error(e)
        if error:
            raise error
        logger.warning("Gemini key validation failed with an unexpected error: %s", type(e).__name__)
        raise GeminiKeyError(
            "Could not verify this key with Google right now. Please try again in a moment.",
            ErrorCode.GEMINI_KEY_UNVERIFIED,
            status=502,
        )
