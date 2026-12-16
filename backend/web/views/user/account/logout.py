import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.exceptions import TokenError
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
                    RefreshToken(refresh_token).blacklist()
                except TokenError:
                    pass  # already expired or revoked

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
