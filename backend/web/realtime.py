"""
用户正在等的后台工作（目前是聊天时生成照片），在 web 进程里的线程池执行。

和 web/tasks.py 的分工，只看一个问题：用户是不是正在等它？
- 在等（照片几秒内要出来）→ 这里。web 常驻内存（不进 swap），Gemini SDK 已经加载，提交后立刻开始。
  代价：web 进程重启时正在做的会丢失。调用方要给记录加状态和超时，不能让前端一直等（见 photo_service）。
- 不在等、但必须做完（背景资料索引、长期记忆、删文件）→ web/tasks.py 的数据库队列，由 worker 执行，重启不丢。

测试时（settings.REALTIME_IMMEDIATE）在当前线程直接执行，这样能看到测试事务里还没提交的数据。
"""
import logging
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.db import close_old_connections

logger = logging.getLogger('chat')

# 同时最多生成 3 张照片，其余排队：机器只有 1 GB 内存，生图时每张要在内存里放几 MB 的图片
_executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix='realtime')


def submit(fn, *args) -> None:
    if settings.REALTIME_IMMEDIATE:
        _run(fn, *args)
    else:
        _executor.submit(_run_in_thread, fn, *args)


def _run(fn, *args) -> None:
    try:
        fn(*args)
    except Exception:
        logger.exception("Realtime job %s failed", getattr(fn, '__qualname__', fn))


def _run_in_thread(fn, *args) -> None:
    # 线程有自己的数据库连接：开始前和结束后都清理一次，避免用到已经断开的连接、或者把连接一直占着
    close_old_connections()
    try:
        _run(fn, *args)
    finally:
        close_old_connections()
