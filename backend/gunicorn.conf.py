# Gunicorn 启动时自动加载当前工作目录下的 gunicorn.conf.py

# 访问日志输出到 stdout，由 docker logs 收集（docker-compose 已限制日志总量）
accesslog = '-'
# 请求经 Cloudflare → Caddy 转发，真实客户端 IP 在 CF-Connecting-IP 头中
access_log_format = '%({cf-connecting-ip}i)s %(t)s "%(r)s" %(s)s %(b)s %(L)ss "%(a)s"'
