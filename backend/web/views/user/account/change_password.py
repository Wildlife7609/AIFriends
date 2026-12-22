from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.services.google_auth import clear_auth_flow_session_markers
from web.utils.errors import BadRequestError


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        old_password = request.data.get('old_password', '').strip()
        new_password = request.data.get('new_password', '').strip()

        if not old_password or not new_password:
            raise BadRequestError('The original password and the new password cannot be empty.')

        if not user.check_password(old_password):
            raise BadRequestError('The original password is incorrect.')

        if len(new_password) < 6:
            raise BadRequestError('The new password must be at least 6 characters long.')

        user.set_password(new_password)
        user.save()
        clear_auth_flow_session_markers(request._request.session)

        return Response({'result': True, 'msg': 'Password changed successfully!'})
