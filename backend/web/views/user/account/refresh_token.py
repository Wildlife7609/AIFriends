import logging
from django.conf import settings
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken

logger = logging.getLogger('django')


class RefreshTokenView(APIView):
    def post(self, request):
        try:
            refresh_token = request.COOKIES.get('refresh_token')
            if not refresh_token:
                return Response({'result': False, 'msg': 'refresh_token is null.'}, status=401)

            token = RefreshToken(refresh_token)

            response = Response({
                'result': True,
                'msg': 'Refresh token success.',
                'access': str(token.access_token)
            })

            # 如果开启了 Token 轮转，生成新 jti 并更新 Cookie（与 login/register 保持一致）
            if settings.SIMPLE_JWT.get('ROTATE_REFRESH_TOKENS', False):
                token.set_jti()
                response.set_cookie(
                    key='refresh_token',
                    value=str(token),
                    httponly=True,
                    samesite='Lax',
                    secure=not settings.DEBUG,  # 生产环境仅通过 HTTPS 发送
                    max_age=86400 * 7
                )

            return response

        except Exception as e:
            logger.error("RefreshToken exception: %s", e, exc_info=True)
            return Response({'result': False, 'msg': 'Token refresh failed. Please log in again.'}, status=401)