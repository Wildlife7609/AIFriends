import os
import sys
import json
import subprocess
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from django.conf import settings
from django.core.cache import caches
from django.test import RequestFactory
from web.views.homepage.index import HomepageIndexView
from web.views.user.account.login import LoginView

ANON_LIMIT = int(settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']['anon'].split('/')[0])
LOGIN_LIMIT = int(settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']['login'].split('/')[0])


def _homepage(cf_ip=None, xff=None):
    headers = {}
    if cf_ip:
        headers['HTTP_CF_CONNECTING_IP'] = cf_ip
    if xff:
        headers['HTTP_X_FORWARDED_FOR'] = xff
    request = RequestFactory().get('/api/homepage/index/', **headers)
    return HomepageIndexView.as_view()(request).status_code


def _login(cf_ip, full=False):
    request = RequestFactory().post(
        '/api/user/account/login/', data=json.dumps({'username': 'nobody', 'password': 'wrong'}),
        content_type='application/json', HTTP_CF_CONNECTING_IP=cf_ip,
    )
    response = LoginView.as_view()(request)
    return response if full else response.status_code


def test_anon_throttle_uses_real_ip():
    """
    测试未登录访客的限流：
    - 同一个真实 IP（CF-Connecting-IP）超过上限后返回 429。
    - 每次伪造不同的 X-Forwarded-For 也绕不过去。
    - 另一个真实 IP 不受影响，单独计数。
    """
    print("=== Testing Anonymous Throttle ===")
    caches['throttle'].clear()

    codes = [_homepage(cf_ip='203.0.113.1', xff=f'10.0.0.{i}') for i in range(ANON_LIMIT + 1)]
    assert codes[:ANON_LIMIT] == [200] * ANON_LIMIT, codes
    assert codes[ANON_LIMIT] == 429, codes
    print(f"✅ 同一真实 IP（每次伪造不同的 X-Forwarded-For）: 前 {ANON_LIMIT} 次 200，第 {ANON_LIMIT + 1} 次 429")

    assert _homepage(cf_ip='203.0.113.2') == 200
    print("✅ 另一个真实 IP: 200，单独计数")

    caches['throttle'].clear()
    print("=== All anonymous throttle checks passed ===")


def test_login_throttle_uses_real_ip():
    """登录接口按真实 IP 每分钟最多 LOGIN_LIMIT 次，防止暴力破解密码。"""
    print("=== Testing Login Throttle ===")
    caches['throttle'].clear()

    codes = [_login('203.0.113.9') for _ in range(LOGIN_LIMIT + 1)]
    assert 429 not in codes[:LOGIN_LIMIT], codes
    assert codes[LOGIN_LIMIT] == 429, codes
    print(f"✅ 同一真实 IP 登录: 前 {LOGIN_LIMIT} 次正常处理，第 {LOGIN_LIMIT + 1} 次 429")

    data = _login('203.0.113.9', full=True).data
    assert data['result'] is False and data['code'] == 'throttled' and data['wait'] > 0, data
    assert f"wait {data['wait']} seconds" in data['msg'], data['msg']
    print(f"✅ 被限流时返回前端能显示的提示: {data['msg']}")

    assert _login('203.0.113.10') != 429
    print("✅ 另一个真实 IP 登录: 不受影响")

    caches['throttle'].clear()
    print("=== All login throttle checks passed ===")


def test_throttle_shared_across_processes():
    """
    模拟多个 gunicorn 进程（线上目前 1 个，以后可能加）：两个独立的 Python 进程用同一个真实 IP 请求，
    计数应该合在一起，总共只放行上限那么多次。
    """
    print("=== Testing Throttle Shared Across Processes ===")
    caches['throttle'].clear()

    per_process = ANON_LIMIT // 2 + 3  # 两个进程加起来超过上限
    script = (
        "import os, django; os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings'); django.setup();"
        "from tests.view_tests.test_throttling import _homepage;"
        f"print(','.join(str(_homepage(cf_ip='203.0.113.50')) for _ in range({per_process})))"
    )
    outputs = []
    for _ in range(2):
        result = subprocess.run([sys.executable, '-c', script], capture_output=True, text=True, cwd=settings.BASE_DIR)
        outputs.append(result.stdout.strip().splitlines()[-1])
    codes = ','.join(outputs).split(',')
    allowed = codes.count('200')
    assert allowed == ANON_LIMIT and codes.count('429') == len(codes) - ANON_LIMIT, codes
    print(f"✅ 两个进程各请求 {per_process} 次（共 {len(codes)} 次）: 放行 {allowed} 次，其余 429，计数是共用的")

    caches['throttle'].clear()
    print("=== All shared-counter checks passed ===")


if __name__ == '__main__':
    test_anon_throttle_uses_real_ip()
    test_login_throttle_uses_real_ip()
    test_throttle_shared_across_processes()
