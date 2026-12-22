"""
统一 DRF API 入口异常处理：
1. 捕获应用级 AppError，标记事务回滚并输出 {"result": false, "code": ..., "msg": ...}；
2. 复用 DRF 内置 exception_handler（保留 HTTP 状态码、响应头与回滚行为），规范化输出格式；
3. 兜底未捕获异常为脱敏 500 JSON，记录不含敏感请求内容的错误日志；支持测试开关按需放行原始异常。
"""
import logging
import math
import traceback
from typing import Any

from django.conf import settings
from rest_framework.exceptions import APIException, Throttled, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler, set_rollback

from web.utils.errors import AppError, ErrorCode
from web.utils.logging import redact_secrets

logger = logging.getLogger('django')

INTERNAL_ERROR_MSG = 'An internal server error occurred. Please try again later.'

STATUS_DEFAULT_CODES: dict[int, str] = {
    400: ErrorCode.BAD_REQUEST,
    401: ErrorCode.UNAUTHENTICATED,
    403: ErrorCode.FORBIDDEN,
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.METHOD_NOT_ALLOWED,
    409: ErrorCode.CONFLICT,
    429: ErrorCode.THROTTLED,
}

# 将 DRF 内置的同义错误码归一到项目精简契约
DRF_CODE_ALIASES: dict[str, str] = {
    'not_authenticated': ErrorCode.UNAUTHENTICATED,
    'authentication_failed': ErrorCode.UNAUTHENTICATED,
    'permission_denied': ErrorCode.FORBIDDEN,
}


def _extract_first_message(data: Any) -> str | None:
    if isinstance(data, str):
        stripped = str(data).strip()
        return stripped or None
    if isinstance(data, list):
        for item in data:
            found = _extract_first_message(item)
            if found:
                return found
    elif isinstance(data, dict):
        if 'detail' in data:
            found = _extract_first_message(data['detail'])
            if found:
                return found
        for key, value in data.items():
            if key == 'detail':
                continue
            found = _extract_first_message(value)
            if found:
                return found
    return None


def _resolve_drf_code(exc: Exception, status_code: int) -> str:
    if isinstance(exc, APIException):
        codes = exc.get_codes()
        if isinstance(codes, str) and codes:
            return DRF_CODE_ALIASES.get(codes, codes)
    return STATUS_DEFAULT_CODES.get(status_code, ErrorCode.BAD_REQUEST)


def _sanitized_context(context: dict[str, Any] | None) -> tuple[str, str, str]:
    if not isinstance(context, dict):
        return 'UnknownView', 'UNKNOWN', 'UNKNOWN'
    view = context.get('view')
    request = context.get('request')
    view_name = type(view).__name__ if view is not None else 'UnknownView'
    method = getattr(request, 'method', 'UNKNOWN') or 'UNKNOWN'
    # request.path 不包含 query string，避免 OAuth code / token 等查询参数进入日志
    path = getattr(request, 'path', 'UNKNOWN') or 'UNKNOWN'
    return view_name, method, path


def _log_server_exception(exc: Exception, context: dict[str, Any] | None) -> None:
    view_name, method, path = _sanitized_context(context)
    try:
        sanitized_tb = redact_secrets(
            ''.join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        )
    except Exception:
        sanitized_tb = f'{type(exc).__name__}: Traceback unavailable.'
    logger.error(
        "Unhandled API exception in %s (%s %s)\n%s",
        view_name,
        method,
        path,
        sanitized_tb,
    )


def api_exception_handler(exc, context):
    if isinstance(exc, AppError):
        set_rollback()
        if exc.status_code >= 500:
            view_name, method, path = _sanitized_context(context)
            logger.warning(
                "AppError %s (%s) in %s (%s %s)",
                exc.status_code,
                exc.code,
                view_name,
                method,
                path,
            )
        return Response(exc.to_payload(), status=exc.status_code)

    response = exception_handler(exc, context)
    if response is not None:
        if response.status_code >= 500:
            _log_server_exception(exc, context)
            response.data = {
                'result': False,
                'code': ErrorCode.INTERNAL_ERROR,
                'msg': INTERNAL_ERROR_MSG,
            }
            return response

        if isinstance(exc, Throttled):
            wait = math.ceil(exc.wait) if exc.wait is not None else None
            msg = (
                f"Too many attempts. Please wait {wait} seconds and try again."
                if wait
                else "Too many attempts. Please try again later."
            )
            response.data = {
                'result': False,
                'code': ErrorCode.THROTTLED,
                'msg': msg,
                'wait': wait,
            }
        elif isinstance(exc, ValidationError):
            details = response.data
            msg = _extract_first_message(details) or 'Invalid request.'
            response.data = {
                'result': False,
                'code': ErrorCode.VALIDATION_ERROR,
                'msg': msg,
                'details': details,
            }
        else:
            code = _resolve_drf_code(exc, response.status_code)
            if isinstance(response.data, dict) and 'msg' in response.data:
                msg = str(response.data['msg'])
            else:
                msg = _extract_first_message(response.data) or 'Request failed.'
            response.data = {
                'result': False,
                'code': code,
                'msg': msg,
            }
        return response

    if getattr(settings, 'API_PROPAGATE_UNHANDLED_EXCEPTIONS', False):
        return None

    set_rollback()
    _log_server_exception(exc, context)
    return Response(
        {
            'result': False,
            'code': ErrorCode.INTERNAL_ERROR,
            'msg': INTERNAL_ERROR_MSG,
        },
        status=500,
    )
