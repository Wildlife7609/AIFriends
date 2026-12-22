from django.conf import settings
from rest_framework.response import Response
from rest_framework.views import APIView
from web.utils.throttling import RealIPScopedRateThrottle
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth.models import User
from web.services.auth_methods import build_user_auth_payload, set_refresh_cookie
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
            details = {}
            if not username:
                details['username'] = ['Please fill in your username.']
            if not password:
                details['password'] = ['Please fill in your password.']
            raise BadRequestError('Username and password cannot be empty.', details=details)

        if len(password) < 6:
            raise BadRequestError(
                'The password must be at least 6 characters long.',
                details={'password': ['The password must be at least 6 characters long.']},
            )

        if User.objects.filter(username=username).exists():
            raise BadRequestError(
                'Username already exists.',
                details={'username': ['Username already exists.']},
            )

        # 创建用户
        user = User.objects.create_user(username=username, password=password)
        refresh_token = RefreshToken.for_user(user)

        response = Response({
            'result': True,
            'msg': 'Register success.',
            'data': build_user_auth_payload(user, access_token=refresh_token.access_token),
        })
        set_refresh_cookie(response, refresh_token)
        return response
