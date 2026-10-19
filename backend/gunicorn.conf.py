# Gunicorn 启动时自动加载当前工作目录下的 gunicorn.conf.py

bind = '0.0.0.0:8000'

# 聊天请求大部分时间在等 Gemini 回复，用线程并发：2 进程 × 4 线程 = 同时处理 8 个请求。
# 线程共享进程内存；SQLite 已开启 WAL 和 IMMEDIATE 事务，可以承受这个并发量。
workers = 2
worker_class = 'gthread'
threads = 4

# gthread 模式下 timeout 只检测进程是否存活，不会结束单个慢请求；
# 单次 Gemini 调用的超时见 web/utils/gemini_key.py 的 GEMINI_TIMEOUT_SECONDS
timeout = 120

# 访问日志输出到 stdout，由 docker logs 收集（docker-compose 已限制日志总量）
accesslog = '-'
# 请求经 Cloudflare → Caddy 转发，真实客户端 IP 在 CF-Connecting-IP 头中
access_log_format = '%({cf-connecting-ip}i)s %(t)s "%(r)s" %(s)s %(b)s %(L)ss "%(a)s"'
