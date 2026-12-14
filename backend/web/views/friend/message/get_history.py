import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.core.files.storage import default_storage
from django.db.models import Prefetch
from web.models.friend import Friend, Message, MessageStatus
from web.utils.storage import resolve_image_url

logger = logging.getLogger('chat')

class GetHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        friend_id = request.query_params.get('friend_id')
        last_message_id = request.query_params.get('last_message_id')
        
        if not friend_id:
            return Response({'result': 'error', 'msg': 'friend_id is required'}, status=400)

        try:
            # 1. 验证好友关系
            friend = Friend.objects.filter(id=friend_id, me__user=request.user).first()
            if not friend:
                return Response({'result': 'error', 'msg': 'Friend not found'}, status=404)

            # 2. 分页游标处理
            try:
                last_message_id = int(last_message_id) if last_message_id else 0
            except ValueError:
                last_message_id = 0

            # 3. 构造查询（只返回已完成的消息和照片，排除生成中或失败的记录）
            done_replies = Prefetch('replies', queryset=Message.objects.filter(status=MessageStatus.DONE))
            messages_query = Message.objects.filter(
                friend=friend,
                reply_to__isnull=True,
                status=MessageStatus.DONE,
            ).prefetch_related(done_replies).order_by('-id')

            if last_message_id > 0:
                messages_query = messages_query.filter(id__lt=last_message_id)

            # 4. 组装消息列表（最多 10 条）
            messages_data = [
                {
                    'id': m.id,
                    'user_message': m.user_message,
                    'output': resolve_image_url(m.output) if m.message_type == 'image' else m.output,
                    'message_type': m.message_type,
                    'audio_url': default_storage.url(m.audio_file) if m.audio_file else '',
                    'create_time': m.create_time.isoformat(),
                    'replies': [
                        {
                            'id': r.id,
                            'output': resolve_image_url(r.output) if r.message_type == 'image' else r.output,
                            'message_type': r.message_type,
                            'create_time': r.create_time.isoformat(),
                        }
                        # pyrefly: ignore [missing-attribute]
                        for r in m.replies.all()
                    ]
                }
                for m in messages_query[:10]
            ]

            return Response({
                'result': 'success',
                'messages': messages_data
            })

        except Exception as e:
            logger.error("GetHistory exception: %s", e, exc_info=True)
            return Response({'result': 'error', 'msg': 'Failed to load chat history.'}, status=500)
