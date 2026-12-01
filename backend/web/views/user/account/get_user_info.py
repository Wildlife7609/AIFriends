import logging
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from web.models.user import UserProfile

logger = logging.getLogger('django')


class GetUserInfoView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            return Response({
                'result': True,
                'msg': 'Success',
                'data': {
                    **request.user.userprofile.to_dict(),
                    'has_usable_password': request.user.has_usable_password(),
                }
            })
        except Exception as e:
            logger.error("GetUserInfo exception: %s", e, exc_info=True)
            return Response({'result': False, 'msg': 'An internal server error occurred. Please try again later.'}, status=500)
