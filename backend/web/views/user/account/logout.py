import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken
from web.services.google_auth import clear_auth_flow_session_markers

logger = logging.getLogger('django')


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            # Revoke the refresh token itself, not just the cookie: a copy of it must stop working too
            refresh_token = request.COOKIES.get('refresh_token')
            if refresh_token:
                try:
                    token = RefreshToken(refresh_token)
                except TokenError:
                    pass  # invalid, expired, or already revoked
                else:
                    token_user_id = token.get(api_settings.USER_ID_CLAIM)
                    current_user_id = getattr(request.user, api_settings.USER_ID_FIELD)
                    if token_user_id is None or str(token_user_id) != str(current_user_id):
                        return Response(
                            {
                                'result': False,
                                'code': 'session_mismatch',
                                'msg': 'Active browser session belongs to another account.',
                            },
                            status=409,
                        )
                    token.blacklist()

            clear_auth_flow_session_markers(request._request.session)

            response = Response({
                'result': True,
                'msg': 'Logout success.',
            })
            response.delete_cookie('refresh_token')
            return response
        except Exception as e:
            logger.error("Logout exception: %s", e, exc_info=True)
            return Response({'result': False, 'msg': 'An internal server error occurred. Please try again later.'}, status=500)
