import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.services.google_auth import clear_auth_flow_session_markers

logger = logging.getLogger('django')


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            user = request.user
            old_password = request.data.get('old_password', '').strip()
            new_password = request.data.get('new_password', '').strip()

            if not old_password or not new_password:
                return Response({'result': False, 'msg': 'The original password and the new password cannot be empty.'}, status=400)

            if not user.check_password(old_password):
                return Response({'result': False, 'msg': 'The original password is incorrect.'}, status=400)

            if len(new_password) < 6:
                return Response({'result': False, 'msg': 'The new password must be at least 6 characters long.'}, status=400)

            user.set_password(new_password)
            user.save()
            clear_auth_flow_session_markers(request._request.session)

            return Response({'result': True, 'msg': 'Password changed successfully!'})
        except Exception as e:
            logger.error("ChangePassword exception: %s", e, exc_info=True)
            return Response({'result': False, 'msg': 'An internal server error occurred. Please try again later.'}, status=500)
