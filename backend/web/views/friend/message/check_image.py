import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from web.models.friend import Message, MessageStatus
from web.services import photo_service
from web.utils.storage import resolve_image_url

logger = logging.getLogger('chat')


class CheckImageView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        parent_message_id = request.query_params.get('parent_message_id')
        if not parent_message_id:
            return Response({'result': 'error', 'msg': 'parent_message_id is required'}, status=400)

        try:
            image_msg = (
                Message.objects.filter(
                    reply_to_id=parent_message_id,
                    message_type='image',
                    friend__me__user=request.user,
                )
                .order_by('-id')
                .first()
            )
            if not image_msg:
                return Response({'result': 'success', 'status': 'pending'})

            status, error_code, error_msg = photo_service.status_of(image_msg)
            if status == MessageStatus.FAILED:
                return Response({
                    'result': 'success',
                    'status': 'failed',
                    'code': error_code,
                    'msg': error_msg,
                })
            if status != MessageStatus.DONE:
                return Response({'result': 'success', 'status': 'pending'})

            return Response({
                'result': 'success',
                'status': 'ready',
                'message': {
                    'id': image_msg.id,
                    'user_message': image_msg.user_message,
                    'output': resolve_image_url(image_msg.output),
                    'message_type': image_msg.message_type,
                    'create_time': image_msg.create_time.isoformat(),
                },
            })

        except Exception as e:
            logger.error("CheckImage exception: %s", e, exc_info=True)
            return Response({'result': 'error', 'msg': 'Failed to check image status. Please try again later.'}, status=500)
