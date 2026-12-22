import logging
from django.conf import settings
from django.contrib.auth.models import User
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken
from web.utils.errors import ErrorCode

logger = logging.getLogger('django')


def _refresh_failed(msg='Token refresh failed. Please log in again.'):
    # Drop the cookie too, so the browser stops retrying a token that will never work again
    response = Response({'result': False, 'code': ErrorCode.UNAUTHENTICATED, 'msg': msg}, status=401)
    response.delete_cookie('refresh_token')
    return response


class RefreshTokenView(APIView):
    def post(self, request):
        try:
            refresh_token = request.COOKIES.get('refresh_token')
            if not refresh_token:
                return Response(
                    {'result': False, 'code': ErrorCode.UNAUTHENTICATED, 'msg': 'refresh_token is null.'},
                    status=401,
                )

            # Checks the signature, the expiry and the blacklist (a token already rotated or logged out)
            try:
                old = RefreshToken(refresh_token)
            except TokenError:
                return _refresh_failed()

            # A valid signature is not enough: the account may have been deleted or deactivated since
            user = User.objects.filter(pk=old.get(api_settings.USER_ID_CLAIM), is_active=True).first()
            if user is None:
                return _refresh_failed()

            # Rotate: every refresh token works once. The old one is revoked, so a copied cookie stops
            # working as soon as the real user refreshes or logs out.
            new = RefreshToken.for_user(user)
            old.blacklist()

            response = Response({
                'result': True,
                'msg': 'Refresh token success.',
                'access': str(new.access_token)
            })
            response.set_cookie(
                key='refresh_token',
                value=str(new),
                httponly=True,
                samesite='Lax',
                secure=not settings.DEBUG,  # 生产环境仅通过 HTTPS 发送
                max_age=86400 * 7
            )
            return response

        except Exception as e:
            logger.error("RefreshToken exception: %s", e, exc_info=True)
            return _refresh_failed()
