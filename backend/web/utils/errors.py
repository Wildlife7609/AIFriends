"""
应用级异常（AppError）与统一错误码定义。

Service 层与工具模块只抛出 AppError 子类，不直接依赖 DRF 的 Request / Response；
入口 api_exception_handler 统一将其转换为标准化 JSON 响应。
"""
from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    # 细分框架语义 / SSE 无状态码事件错误码
    VALIDATION_ERROR = 'validation_error'
    THROTTLED = 'throttled'
    SERVICE_UNAVAILABLE = 'service_unavailable'
    INTERNAL_ERROR = 'internal_error'

    # 业务错误码（仅保留前端联动或区分细分语义所需的码）
    SESSION_MISMATCH = 'session_mismatch'
    REAUTH_REQUIRED = 'reauth_required'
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

    - 构造契约：非空提示语 `msg` + 可选 `ErrorCode` 枚举（普通 HTTP 4xx/5xx 无需重复输出通用 code）；
    - 通用 HTTP 语义子类保持 `status_code` 固定，避免异常类型与状态码冲突。
    """

    status_code: int = 400
    default_code: ErrorCode | None = None

    def __init__(
        self,
        msg: str,
        code: ErrorCode | None = None,
        details: dict[str, Any] | None = None,
    ):
        if not isinstance(msg, str) or not msg.strip():
            raise ValueError('msg must be a non-empty string.')
        resolved_code = self.default_code if code is None else code
        if resolved_code is not None and not isinstance(resolved_code, ErrorCode):
            raise TypeError('code must be an ErrorCode or None.')
        if details is not None and not isinstance(details, dict):
            raise TypeError('details must be a dict or None.')

        super().__init__(msg)
        self.msg = msg
        self.code = resolved_code
        self.details = details

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {'msg': self.msg}
        if self.code is not None:
            payload['code'] = self.code
        if self.details:
            payload['details'] = self.details
        return payload


class BadRequestError(AppError):
    status_code = 400


class NotFoundError(AppError):
    status_code = 404


class ConflictError(AppError):
    status_code = 409
