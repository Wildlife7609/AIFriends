from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.models.user import PhotoQuality, UserProfile
from web.utils.image_models import get_photo_quality


class PhotoQualityView(APIView):
    """The user's 📷 photo quality: 'fast' or 'hd'. Model names never leave the server."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({'result': True, 'data': {'photo_quality': get_photo_quality(request.user)}})

    def post(self, request):
        quality = request.data.get('photo_quality')
        if quality not in PhotoQuality.values:
            return Response({'result': False, 'msg': 'Unknown photo quality.'}, status=400)
        UserProfile.objects.filter(user=request.user).update(photo_quality=quality)
        return Response({'result': True, 'msg': 'Photo quality saved.', 'data': {'photo_quality': quality}})
