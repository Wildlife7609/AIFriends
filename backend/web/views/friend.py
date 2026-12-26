"""Friend & Message domain HTTP views (thin routes: parse_input -> service -> Response)."""
import json

from django.http import StreamingHttpResponse
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import BaseRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from web.serializers.common import parse_input
from web.serializers.friend import (
    ASRQuery,
    CheckImageQuery,
    FriendChatInput,
    FriendGetOrCreateInput,
    FriendListQuery,
    FriendRemoveInput,
    GetHistoryQuery,
    MessageTTSInput,
    friend_created_to_dict,
    friend_list_item_to_dict,
    image_message_to_dict,
    message_history_item_to_dict,
)
from web.services import friend_service


class SSERenderer(BaseRenderer):
    """Pseudo-renderer to prevent DRF content negotiation errors on text/event-stream."""
    media_type = 'text/event-stream'
    format = 'txt'

    def render(self, data, accepted_media_type=None, renderer_context=None):
        if isinstance(data, (dict, list)):
            return json.dumps(data, ensure_ascii=False)
        return data


class FriendGetListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        query = parse_input(FriendListQuery, request.query_params)
        friends = friend_service.list_friends(request.user, query['items_count'])
        return Response({
            'result': True,
            'msg': 'Success',
            'data': [friend_list_item_to_dict(f) for f in friends],
        })


class FriendGetOrCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        data = parse_input(FriendGetOrCreateInput, request.data)
        friend, character, created = friend_service.get_or_create_friend(request.user, data['character_id'])
        return Response({
            'result': True,
            'created': created,
            'msg': 'Friend added!' if created else 'Already friends.',
            'data': friend_created_to_dict(friend, character),
        })


class FriendRemoveView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        data = parse_input(FriendRemoveInput, request.data)
        friend_service.remove_friend(request.user, data['friend_id'])
        return Response({'result': True, 'msg': 'Friend removed successfully.'})


class FriendChatView(APIView):
    permission_classes = [IsAuthenticated]
    renderer_classes = [SSERenderer]

    def post(self, request):
        data = parse_input(FriendChatInput, request.data)
        stream = friend_service.start_chat_stream(
            request.user,
            friend_id=data['friend_id'],
            message=data['message'],
            voice_enabled=data['voice_enabled'],
            photo_requested=data['photo'],
            search_allowed=data['search'],
        )
        response = StreamingHttpResponse(stream, content_type='text/event-stream')
        response['Cache-Control'] = 'no-cache'
        response['X-Accel-Buffering'] = 'no'
        return response


class GetHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        query = parse_input(GetHistoryQuery, request.query_params)
        messages = friend_service.get_chat_history(
            request.user, query['friend_id'], query['last_message_id']
        )
        return Response({
            'result': True,
            'messages': [message_history_item_to_dict(m) for m in messages],
        })


class CheckImageView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        query = parse_input(CheckImageQuery, request.query_params)
        outcome = friend_service.check_message_image(request.user, query['parent_message_id'])
        if outcome['status'] == 'failed':
            return Response({
                'result': True,
                'status': 'failed',
                'code': outcome['code'],
                'msg': outcome['msg'],
            })
        if outcome['status'] != 'ready':
            return Response({'result': True, 'status': 'pending'})
        return Response({
            'result': True,
            'status': 'ready',
            'message': image_message_to_dict(outcome['image_msg']),
        })


class ASRView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        query = parse_input(ASRQuery, request.query_params)
        text = friend_service.transcribe_audio(
            request.user,
            request.body,
            mime_type=request.content_type or 'audio/webm',
            friend_id=query['friend_id'],
        )
        return Response({'result': True, 'text': text})


class MessageTTSView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        data = parse_input(MessageTTSInput, request.data)
        message_id = data.get('message_id')

        # 模式一：试听（Audition）模式（无 message_id）
        if not message_id:
            tts_config = {k: data[k] for k in ('style', 'pace', 'accent') if data.get(k)}
            audio_b64, audio_format = friend_service.synthesize_audition(
                request.user,
                text=data['text'],
                voice_id=data['voice_id'],
                gender=data.get('gender') or 'female',
                tts_config=tts_config or None,
            )
            return Response({'result': True, 'audio': audio_b64, 'format': audio_format})

        # 模式二：已有消息语音合成模式
        audio_url = friend_service.synthesize_message_audio(request.user, message_id)
        return Response({'result': True, 'audio_url': audio_url})
