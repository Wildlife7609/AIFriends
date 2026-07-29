from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.core.files.storage import default_storage
from web.models.friend import Friend, Message

class GetHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        friend_id = request.query_params.get('friend_id')
        last_message_id = request.query_params.get('last_message_id')
        
        if not friend_id:
            return Response({'result': 'error', 'msg': 'friend_id is required'}, status=400)
            
        try:
            friend = Friend.objects.get(id=friend_id, me__user=request.user)
        except Friend.DoesNotExist:
            return Response({'result': 'error', 'msg': 'Friend not found'}, status=404)
            
        messages_query = Message.objects.filter(friend=friend, reply_to__isnull=True).prefetch_related('replies')
        
        try:
            last_message_id = int(last_message_id) if last_message_id else 0
        except ValueError:
            last_message_id = 0
            
        if last_message_id > 0:
            messages_query = messages_query.filter(id__lt=last_message_id)
            
        # Get latest 10 messages for this page
        messages = list(messages_query.order_by('-id')[:10])
        
        messages_data = []
        for m in messages:
            output_val = m.output  # 保留相对路径，前端拼接 HTTP_URL
            audio_url = ""
            if m.audio_file:
                audio_url = default_storage.url(m.audio_file)

            replies_data = []
            # pyrefly: ignore [missing-attribute]
            for r in m.replies.all():
                r_output = r.output  # 保留相对路径，前端拼接 HTTP_URL
                replies_data.append({
                    'id': r.id,
                    'output': r_output,
                    'message_type': r.message_type,
                    'create_time': r.create_time.isoformat()
                })

            messages_data.append({
                'id': m.id,
                'user_message': m.user_message,
                'output': output_val,
                'message_type': m.message_type,
                'audio_url': audio_url,
                'create_time': m.create_time.isoformat(),
                'replies': replies_data
            })
            
        return Response({
            'result': 'success',
            'messages': messages_data
        })
