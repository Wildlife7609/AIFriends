from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.models.friend import Message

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
        except Exception as e:
            import logging
            logging.getLogger('chat').error("CheckImage exception: %s", e, exc_info=True)
            return Response({'result': 'error', 'msg': 'Failed to check image status. Please try again later.'}, status=500)

        if image_msg:
            return Response({
                'result': 'success',
                'status': 'ready',
                'message': {
                    'id': image_msg.id,
                    'user_message': image_msg.user_message,
                    'output': image_msg.output,
                    'message_type': image_msg.message_type,
                    'create_time': image_msg.create_time.isoformat()
                }
            })
        else:
            return Response({
                'result': 'success',
                'status': 'pending'
            })
