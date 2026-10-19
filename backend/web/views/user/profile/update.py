import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.db import transaction
from django.contrib.auth.models import User
from web.views.utils.photo import remove_old_photo
from web.utils.uploads import AVATAR_SIDE, InvalidUpload, cleaned_upload

logger = logging.getLogger('django')


class UpdateProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            user = request.user
            user_profile = user.userprofile
            username = request.data.get('username', '').strip()
            profile = request.data.get('profile', '').strip()[:500]
            # 只接受真正的图片，重新保存为 JPEG/PNG（见 web/utils/uploads.py）
            photo = cleaned_upload(request, 'photo', 'Profile photo', AVATAR_SIDE)

            if not username:
                return Response({"result": False, "msg": "Username is required"}, status=400)
            if not profile:
                return Response({"result": False, "msg": "Profile is required"}, status=400)
            if username != user.username and User.objects.filter(username=username).exists():
                return Response({"result": False, "msg": "Username already exists"}, status=400)

            old_photo = None
            if photo:
                old_photo = user_profile.photo
                user_profile.photo = photo

            user.username = username
            user_profile.profile = profile

            # 引入 Django 的 transaction 原子锁（save 会自动更新 update_time）
            with transaction.atomic():
                user_profile.save()
                user.save()

            # 全部安全落袋后，再动手删旧的！
            if old_photo:
                remove_old_photo(old_photo)

            return Response({
                "result": True,
                "msg": "Profile updated successfully",
                "data": user_profile.to_dict(),
            })

        except InvalidUpload as e:
            return Response({"result": False, "msg": e.msg}, status=400)
        except Exception as e:
            logger.error("UpdateProfile exception: %s", e, exc_info=True)
            return Response({"result": False, "msg": "An internal server error occurred. Please try again later."}, status=500)
