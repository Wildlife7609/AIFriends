import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.models.friend import Friend

logger = logging.getLogger('django')


class FriendGetListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            try:
                items_count = max(0, int(request.query_params.get('items_count', 0)))
            except (ValueError, TypeError):
                items_count = 0

            friends_raw = (
                Friend.objects
                .filter(me__user=request.user)
                .select_related('character__author__user')
                .order_by('-last_chat_time', '-create_time')[items_count: items_count + 20]
            )

            data = [
                {
                    'friend_id': friend.id,
                    'last_chat_time': friend.last_chat_time,
                    'message_count': friend.message_count,
                    'create_time': friend.create_time,
                    'character': friend.character.to_card_dict(),
                    # 删除这个聊天后能否重新开始：私密角色只有作者本人能重新添加（与 get_or_create 的规则一致）
                    'can_restart': friend.character.is_public or friend.character.author_id == friend.me_id,
                }
                for friend in friends_raw
            ]

            return Response({
                'result': True,
                'msg': 'Success',
                'data': data
            })

        except Exception as e:
            logger.error("FriendGetList exception: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': 'An internal server error occurred while retrieving friends list. Please try again later.'
            }, status=500)
