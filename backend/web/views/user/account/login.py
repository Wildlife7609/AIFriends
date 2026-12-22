from web.utils.throttling import RealIPScopedRateThrottle
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth import authenticate
from rest_framework.views import APIView
from rest_framework.response import Response
from web.services.auth_methods import build_user_auth_payload, set_refresh_cookie
from web.utils.errors import BadRequestError


class LoginView(APIView):
    throttle_classes = [RealIPScopedRateThrottle]
    throttle_scope = 'login'

    def post(self, request, *arg, **kwargs):
        username = request.data.get('username', '').strip()
        password = request.data.get('password', '').strip()
        if not username or not password:
            raise BadRequestError('username or password is null.')

        user = authenticate(username=username, password=password)
        if user:
            refresh = RefreshToken.for_user(user)  # generate access token and refresh token
            response = Response({
                'result': True,
                'msg': 'Login success.',
                'data': build_user_auth_payload(user, access_token=refresh.access_token),
            })
            set_refresh_cookie(response, refresh)
            return response
        raise BadRequestError('Invalid username or password.')
