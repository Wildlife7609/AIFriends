import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.core.cache import caches
from web.models.friend import Message
from web.services.agent_service import image_failure_cache_key
from web.utils.storage import resolve_image_url

logger = logging.getLogger('chat')

class CheckImageView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        parent_message_id = request.query_params.get('parent_message_id')
        if not parent_message_id:
            return Response({'result': 'error', 'msg': 'parent_message_id is required'}, status=400)

        try:
            # Query the database to find if there is an image reply associated with the parent message
            image_msg = Message.objects.filter(
                reply_to_id=parent_message_id,
                message_type='image',
                friend__me__user=request.user
            ).first()

            if not image_msg:
                # 后台生图失败时会记录原因，前端据此停止轮询并告诉用户
                failure = caches['shared'].get(image_failure_cache_key(parent_message_id))
                if failure and Message.objects.filter(id=parent_message_id, friend__me__user=request.user).exists():
                    return Response({
                        'result': 'success',
                        'status': 'failed',
                        'code': failure['code'],
                        'msg': failure['msg'],
                    })
                return Response({
                    'result': 'success',
                    'status': 'pending'
                })

            return Response({
                'result': 'success',
                'status': 'ready',
                'message': {
                    'id': image_msg.id,
                    'user_message': image_msg.user_message,
                    'output': resolve_image_url(image_msg.output),
                    'message_type': image_msg.message_type,
                    'create_time': image_msg.create_time.isoformat()
                }
            })

        except Exception as e:
            logger.error("CheckImage exception: %s", e, exc_info=True)
            return Response({'result': 'error', 'msg': 'Failed to check image status. Please try again later.'}, status=500)
