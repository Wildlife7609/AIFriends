from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from web.services.auth_methods import build_user_auth_payload


class GetUserInfoView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({
            'result': True,
            'msg': 'Success',
            'data': build_user_auth_payload(request.user),
        })
