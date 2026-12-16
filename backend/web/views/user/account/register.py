import logging
from django.conf import settings
from rest_framework.response import Response
from rest_framework.views import APIView
from web.utils.throttling import RealIPScopedRateThrottle
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth.models import User
from web.services.auth_methods import get_auth_methods, has_usable_password

logger = logging.getLogger('django')


class RegisterView(APIView):
    throttle_classes = [RealIPScopedRateThrottle]
    throttle_scope = 'login'

    def post(self, request):
        if not settings.ALLOW_REGISTRATION:
            return Response({
                'result': False,
                'msg': 'Registration is currently unavailable.'
            }, status=400)

        try:
            username = request.data.get('username', '').strip()
            password = request.data.get('password', '').strip()

            if not username or not password:
                return Response({'result': False, 'msg': 'Username and password cannot be empty.'}, status=400)

            if len(password) < 6:
                return Response({'result': False, 'msg': 'The password must be at least 6 characters long.'}, status=400)

            if User.objects.filter(username=username).exists():
                return Response({'result': False, 'msg': 'Username already exists.'}, status=400)

            # 创建用户
            user = User.objects.create_user(username=username, password=password)
            refresh_token = RefreshToken.for_user(user)

            response = Response({
                'result': True,
                'msg': 'Register success.',
                'data': {
                    'access_token': str(refresh_token.access_token),
                    'has_usable_password': has_usable_password(user),
                    'auth_methods': get_auth_methods(user),
                    # pyrefly: ignore [missing-attribute]
                    **user.userprofile.to_dict()
                }
            })
            response.set_cookie(
                key='refresh_token',
                value=str(refresh_token),
                httponly=True,
                samesite='Lax',
                secure=not settings.DEBUG,  # 生产环境仅通过 HTTPS 发送
                max_age=86400 * 7
            )
            return response

        except Exception as e:
            logger.error("Register exception: %s", e, exc_info=True)
            return Response({'result': False, 'msg': 'An internal server error occurred. Please try again later.'}, status=500)
