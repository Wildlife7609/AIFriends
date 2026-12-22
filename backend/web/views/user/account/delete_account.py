import logging
from django.db import transaction
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from allauth.socialaccount.models import SocialAccount

from web.models.character import Character
from web.models.friend import Friend
from web.utils.errors import BadRequestError
from web.utils.throttling import RealIPScopedRateThrottle

logger = logging.getLogger('django')


class DeleteAccountView(APIView):
    """
    GET：删除前告诉用户会删掉什么（自己的角色数，以及别人和这些角色的聊天数）。
    POST：确认密码后删除账号。账号下的一切会级联删除（角色、聊天、Key 等），
    图片、语音和背景资料索引由 web/signals.py 在提交后清理。
    """
    permission_classes = [IsAuthenticated]
    throttle_classes = [RealIPScopedRateThrottle]
    throttle_scope = 'login'  # 和登录一样限制次数，防止借此猜密码

    def get(self, request):
        characters = Character.objects.filter(author__user=request.user)
        others_chats = Friend.objects.filter(character__in=characters).exclude(me__user=request.user)
        return Response({
            'result': True,
            'data': {'characters': characters.count(), 'others_chats': others_chats.count()},
        })

    def post(self, request):
        user = request.user
        if user.is_superuser:
            # 管理员账号只能在服务器上处理，避免误删
            raise BadRequestError("Admin accounts can't be deleted here.")
        if user.has_usable_password():
            if not user.check_password(request.data.get('password', '')):
                raise BadRequestError('Incorrect password.')
        else:
            if not SocialAccount.objects.filter(user=user, provider='google').exists():
                raise BadRequestError('Account deletion is unavailable.')
            confirmation = request.data.get('username_confirmation', '')
            if not isinstance(confirmation, str) or confirmation.strip() != user.username:
                raise BadRequestError('Username confirmation does not match.')

        user_id = user.id
        with transaction.atomic():
            user.delete()
        logger.info("Account deleted: user=%s", user_id)
        response = Response({'result': True, 'msg': 'Your account has been deleted.'})
        response.delete_cookie('refresh_token')
        return response
