from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from web.services.auth_methods import get_auth_methods, has_usable_password


class GetUserInfoView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        auth_methods = get_auth_methods(request.user)
        return Response({
            'result': True,
            'msg': 'Success',
            'data': {
                **request.user.userprofile.to_dict(),
                'has_usable_password': has_usable_password(request.user),
                'auth_methods': auth_methods,
            }
        })
