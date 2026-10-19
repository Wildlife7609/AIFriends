"""
让 DRF 自动生成的错误（限流、未登录、无权限等）也使用 {"result": false, "msg": ...} 格式。
前端统一读取 msg；DRF 默认只返回 {"detail": ...}，前端只能显示 "Request failed with status code 429" 这类报错。
"""
import math

from rest_framework.exceptions import Throttled
from rest_framework.views import exception_handler


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, Throttled):
        wait = math.ceil(exc.wait) if exc.wait is not None else None
        msg = (f"Too many attempts. Please wait {wait} seconds and try again."
               if wait else "Too many attempts. Please try again later.")
        response.data = {'result': False, 'code': 'throttled', 'msg': msg, 'wait': wait}
    elif isinstance(response.data, dict) and 'msg' not in response.data and 'detail' in response.data:
        response.data = {**response.data, 'result': False, 'msg': str(response.data['detail'])}
    return response
