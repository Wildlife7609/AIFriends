"""
Run all automated tests in one command (no real Gemini calls, no live storage).

Usage (from the backend directory):
    python -m tests.run_all            # Show test results only
    python -m tests.run_all --verbose  # Also show application logs

Exits with a non-zero status if any test fails, suitable for pre-deploy checks.
"""
import os
import sys
import time
import logging
import importlib
import subprocess
import traceback
from pathlib import Path

# Must be set before Django loads settings: local .env uses the live GCS bucket, so force local storage for tests
os.environ['USE_GCS'] = 'False'
os.environ['TASKS_IMMEDIATE'] = 'True'  # Run background tasks inline on enqueue so tests don't need a separate worker
os.environ.pop('GEMINI_API_KEY', None)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")

import django  # noqa: E402
django.setup()

from django.conf import settings  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parent.parent
VIEW_TESTS_DIR = Path(__file__).resolve().parent / 'view_tests'
DJANGO_TEST_MODULES = [
    'tests.test_tts_service',
    'tests.test_account_deletion_cascade',
    'tests.test_google_login_scaffold',
    'tests.test_google_login_flow',
    'tests.test_auth_methods',
    'tests.test_google_connect_flow',
    'tests.test_google_disconnect',
    'tests.test_set_password_and_policy',
    'tests.test_refresh_token',
    'tests.test_exception_handler',
    'tests.test_data_model_invariants',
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
        sys.exit("❌ USE_GCS is still True; refusing to run tests to avoid touching live storage")
    if '--verbose' not in sys.argv:
        logging.disable(logging.CRITICAL)

    results = run_function_tests() + run_django_tests()

    print("\n" + "═" * 70)
    for label, ok, seconds, _ in results:
        print(f"{'✅' if ok else '❌'} {label:62} {seconds:5.1f}s")
    failed = [r for r in results if not r[1]]
    print("═" * 70)
    print(f"Total {len(results)} test suites: {len(results) - len(failed)} passed, {len(failed)} failed")
    for label, _, _, detail in failed:
        print(f"\n──── ❌ {label} ────\n{detail}")
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
