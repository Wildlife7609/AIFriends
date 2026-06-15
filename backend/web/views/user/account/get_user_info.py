from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from web.models.user import UserProfile
from django.contrib.auth.models import User

class GetUserInfoView(APIView):
    # Allow guests to fetch public profiles
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            user = request.user
            user_profile = UserProfile.objects.get(user=user)
            return Response({
                'result': True,
                'msg': 'Success',
                'data': {
                    'user_id': user.id,
                    'username': user.username,
                    'photo': user_profile.photo.url,
                    'profile': user_profile.profile,
                }
            })
        except Exception as e:
            return Response({'result': False, 'msg': str(e)})