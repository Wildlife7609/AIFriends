from django.conf import settings
from rest_framework.response import Response
from rest_framework.views import APIView
from web.utils.throttling import RealIPScopedRateThrottle
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth.models import User
from web.services.auth_methods import get_auth_methods, has_usable_password
from web.utils.errors import BadRequestError


class RegisterView(APIView):
    throttle_classes = [RealIPScopedRateThrottle]
    throttle_scope = 'login'

    def post(self, request):
        if not settings.ALLOW_REGISTRATION:
            raise BadRequestError('Registration is currently unavailable.')

        username = request.data.get('username', '').strip()
        password = request.data.get('password', '').strip()

        if not username or not password:
            raise BadRequestError('Username and password cannot be empty.')

        if len(password) < 6:
            raise BadRequestError('The password must be at least 6 characters long.')

        if User.objects.filter(username=username).exists():
            raise BadRequestError('Username already exists.')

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
