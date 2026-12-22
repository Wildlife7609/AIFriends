"""
应用级异常（AppError）与统一错误码定义。

Service 层与工具模块只抛出 AppError 子类，不直接依赖 DRF 的 Request / Response；
入口 api_exception_handler 统一将其转换为标准化 JSON 响应。
"""
from enum import StrEnum
from typing import Any


RESERVED_ERROR_KEYS = frozenset({'result', 'code', 'msg'})
ALLOWED_EXTRA_KEYS = frozenset({'wait', 'details'})


class ErrorCode(StrEnum):
    # 通用 HTTP / 框架错误码
    BAD_REQUEST = 'bad_request'
    VALIDATION_ERROR = 'validation_error'
    UNAUTHENTICATED = 'unauthenticated'
    FORBIDDEN = 'forbidden'
    NOT_FOUND = 'not_found'
    METHOD_NOT_ALLOWED = 'method_not_allowed'
    CONFLICT = 'conflict'
    THROTTLED = 'throttled'
    SERVICE_UNAVAILABLE = 'service_unavailable'
    INTERNAL_ERROR = 'internal_error'

    # 已有业务错误码（按需扩展，仅保留前端/安全需要区分的语义）
    SESSION_MISMATCH = 'session_mismatch'
    GEMINI_KEY_MISSING = 'gemini_key_missing'
    GEMINI_KEY_INVALID = 'gemini_key_invalid'
    GEMINI_KEY_FORBIDDEN = 'gemini_key_forbidden'
    GEMINI_QUOTA_EXCEEDED = 'gemini_quota_exceeded'
    GEMINI_PAID_REQUIRED = 'gemini_paid_required'
    GEMINI_SEARCH_UNAVAILABLE = 'gemini_search_unavailable'
    GEMINI_KEY_UNVERIFIED = 'gemini_key_unverified'


class AppError(Exception):
    """
    应用级异常基类。

    - 构造契约：非空提示语 `msg` + `ErrorCode` 枚举（通用 HTTP 子类可自带默认 `code`，也可按需覆盖）；
    - 通用 HTTP 语义子类保持 `status_code` 固定，避免异常类型与状态码冲突；
    - `extra` 做浅拷贝并限制白名单字段与数据契约（`wait`、`details`），禁止覆盖核心字段。
    """

    status_code: int = 400
    default_code: ErrorCode | None = None

    def __init__(
        self,
        msg: str,
        code: ErrorCode | None = None,
        extra: dict[str, Any] | None = None,
    ):
        if not isinstance(msg, str) or not msg.strip():
            raise ValueError('msg must be a non-empty string.')
        resolved_code = self.default_code if code is None else code
        if not isinstance(resolved_code, ErrorCode):
            raise TypeError('code must be an ErrorCode.')

        super().__init__(msg)
        self.msg = msg
        self.code = resolved_code
        self.extra = self._sanitize_extra(extra)

    @staticmethod
    def _sanitize_extra(extra: dict[str, Any] | None) -> dict[str, Any]:
        if extra is None:
            return {}
        if not isinstance(extra, dict):
            raise ValueError('extra must be a dict.')
        if not extra:
            return {}

        copied = dict(extra)
        reserved = RESERVED_ERROR_KEYS.intersection(copied)
        if reserved:
            raise ValueError(f"extra cannot override core error fields: {sorted(reserved)}")
        disallowed = set(copied) - ALLOWED_EXTRA_KEYS
        if disallowed:
            raise ValueError(f"extra contains disallowed fields: {sorted(disallowed)}")

        if 'wait' in copied:
            wait = copied['wait']
            if wait is not None and (isinstance(wait, bool) or not isinstance(wait, int) or wait < 0):
                raise ValueError("extra['wait'] must be None or a non-negative integer.")

        if 'details' in copied:
            details = copied['details']
            if not isinstance(details, (dict, list)):
                raise ValueError("extra['details'] must be a dict or list.")

        return copied

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            'result': False,
            'code': self.code,
            'msg': self.msg,
        }
        if self.extra:
            payload.update(self.extra)
        return payload


class BadRequestError(AppError):
    status_code = 400
    default_code = ErrorCode.BAD_REQUEST


class ForbiddenError(AppError):
    status_code = 403
    default_code = ErrorCode.FORBIDDEN


class NotFoundError(AppError):
    status_code = 404
    default_code = ErrorCode.NOT_FOUND


class ConflictError(AppError):
    status_code = 409
    default_code = ErrorCode.CONFLICT


class ServiceUnavailableError(AppError):
    status_code = 503
    default_code = ErrorCode.SERVICE_UNAVAILABLE
