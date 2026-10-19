"""
限流按真实访客计数，并让所有 gunicorn 进程共用同一份计数。

DRF 默认用 X-Forwarded-For 识别访客，但请求经过 Cloudflare → Caddy 后，
这个值变成了 Cloudflare 服务器的 IP，导致限流对未登录访客基本无效。
"""
from django.core.cache import caches
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle, ScopedRateThrottle


class RealClientIPMixin:
    # 存在文件里，多个 gunicorn 进程读写同一份计数（默认缓存是每个进程各自的内存）
    cache = caches['throttle']

    def get_ident(self, request):
        # CF-Connecting-IP 由 Cloudflare 填入真实访客 IP，并覆盖访客自己伪造的值。
        # 只有在服务器只接受 Cloudflare 连接时才可信（GCP 防火墙规则 allow-https-cloudflare-only）；
        # 如果去掉 Cloudflare 或放开防火墙，必须改回其他识别方式。
        cf_ip = request.META.get('HTTP_CF_CONNECTING_IP', '').strip()
        return cf_ip or request.META.get('REMOTE_ADDR')


class RealIPAnonRateThrottle(RealClientIPMixin, AnonRateThrottle):
    pass


class RealIPUserRateThrottle(RealClientIPMixin, UserRateThrottle):
    pass


class RealIPScopedRateThrottle(RealClientIPMixin, ScopedRateThrottle):
    pass
