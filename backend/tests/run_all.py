"""
一键运行所有自动化测试（不调用真实 Gemini、不碰线上存储）。

用法（在 backend 目录下）：
    python -m tests.run_all            # 只显示测试结果
    python -m tests.run_all --verbose  # 同时显示网站日志

任何一项失败都会以非 0 状态退出，可用于部署前检查。
"""
import os
import sys
import time
import logging
import importlib
import subprocess
import traceback
from pathlib import Path

# 必须在 Django 加载配置之前设置：本地开发的 .env 用的是线上存储桶，测试一律改用本地存储
os.environ['USE_GCS'] = 'False'
os.environ['TASKS_IMMEDIATE'] = 'True'  # 后台任务在投递时当场执行，测试不需要单独的 worker 进程
os.environ.pop('GEMINI_API_KEY', None)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")

import django  # noqa: E402
django.setup()

from django.conf import settings  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parent.parent
VIEW_TESTS_DIR = Path(__file__).resolve().parent / 'view_tests'
DJANGO_TEST_MODULES = [
    'tests.test_tts_utils',
    'tests.test_account_deletion_cascade',
    'tests.test_google_login_scaffold',
    'tests.test_google_login_flow',
    'tests.test_auth_methods',
    'tests.test_google_connect_flow',
    'tests.test_refresh_token',
]


def run_function_tests():
    results = []
    for path in sorted(VIEW_TESTS_DIR.glob('test_*.py')):
        module = importlib.import_module(f'tests.view_tests.{path.stem}')
        tests = [obj for name, obj in vars(module).items()
                 if name.startswith('test_') and callable(obj) and getattr(obj, '__module__', '') == module.__name__]
        for test in tests:
            label = f'{path.stem}.{test.__name__}'
            start = time.monotonic()
            try:
                test()
                results.append((label, True, time.monotonic() - start, ''))
            except Exception:
                results.append((label, False, time.monotonic() - start, traceback.format_exc()))
    return results


def run_django_tests():
    results = []
    for module in DJANGO_TEST_MODULES:
        start = time.monotonic()
        proc = subprocess.run([sys.executable, 'manage.py', 'test', module, '-v', '0'],
                              cwd=BACKEND_DIR, capture_output=True, text=True, env=os.environ.copy())
        results.append((module, proc.returncode == 0, time.monotonic() - start, proc.stderr[-2000:]))
    return results


def main():
    if settings.USE_GCS:
        sys.exit("❌ USE_GCS 仍为 True，拒绝运行测试，以免碰到线上存储")
    if '--verbose' not in sys.argv:
        logging.disable(logging.CRITICAL)

    results = run_function_tests() + run_django_tests()

    print("\n" + "═" * 70)
    for label, ok, seconds, _ in results:
        print(f"{'✅' if ok else '❌'} {label:62} {seconds:5.1f}s")
    failed = [r for r in results if not r[1]]
    print("═" * 70)
    print(f"共 {len(results)} 组测试：通过 {len(results) - len(failed)}，失败 {len(failed)}")
    for label, _, _, detail in failed:
        print(f"\n──── ❌ {label} ────\n{detail}")
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
