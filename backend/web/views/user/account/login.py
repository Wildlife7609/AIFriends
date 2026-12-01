import logging
from django.conf import settings
from web.utils.throttling import RealIPScopedRateThrottle
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth import authenticate
from rest_framework.views import APIView
from rest_framework.response import Response

logger = logging.getLogger('django')


class LoginView(APIView):
    throttle_classes = [RealIPScopedRateThrottle]
    throttle_scope = 'login'

    def post(self, request, *arg, **kwargs):
        try:
            username = request.data.get('username', '').strip()
            password = request.data.get('password', '').strip()
            if not username or not password:
                return Response({'result': False, 'msg': 'username or password is null.'}, status=400)

            user = authenticate(username=username, password=password)
            if user:
                refresh = RefreshToken.for_user(user)  # generate access token and refresh token
                response = Response({
                    'result': True,
                    'msg': 'Login success.',
                    'data': {
                        'access_token': str(refresh.access_token),
                        'has_usable_password': user.has_usable_password(),
                        # pyrefly: ignore [missing-attribute]
                        **user.userprofile.to_dict()
                    }
                })
                response.set_cookie(
                    key='refresh_token',
                    value=str(refresh),
                    httponly=True,
                    samesite='Lax',
                    secure=not settings.DEBUG,  # 生产环境仅通过 HTTPS 发送
                    max_age=86400 * 7
                )
                return response
            return Response({'result': False, 'msg': 'Invalid username or password.'}, status=400)
        except Exception as e:
            logger.error("Login exception: %s", e, exc_info=True)
            return Response({'result': False, 'msg': 'Server internal error. Please try again.'}, status=500)
