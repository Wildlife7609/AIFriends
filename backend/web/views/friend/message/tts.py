import uuid
import logging
import base64
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from web.models.friend import Message
from web.utils.tts import synthesize_audio

logger = logging.getLogger(__name__)

class MessageTTSView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        message_id = request.data.get('message_id')
        text = request.data.get('text')
        voice_id = request.data.get('voice_id')
        gender = request.data.get('gender', 'female')

        # 清洗 message_id
        if message_id and str(message_id).strip() in ('', 'None', 'undefined'):
            message_id = None

        # 模式一：试听（Audition）模式（无 message_id）
        if not message_id:
            if text and voice_id:
                try:
                    tts_config = {
                        'style': request.data.get('style', ''),
                        'pace': request.data.get('pace', ''),
                        'accent': request.data.get('accent', ''),
                    }
                    has_config = any(tts_config.values())

                    audio_bytes, audio_format = synthesize_audio(
                        text, voice_id, gender, tts_config=tts_config if has_config else None
                    )
                    if not audio_bytes:
                        return Response({'result': 'error', 'msg': 'Could not synthesize speech'}, status=500)

                    return Response({
                        'result': 'success',
                        'audio': base64.b64encode(audio_bytes).decode('utf-8'),
                        'format': audio_format,
                        'audio_truncated': False
                    })
                except Exception as e:
                    logger.error("TTS synthesis audition exception: %s", e, exc_info=True)
                    return Response({'result': 'error', 'msg': 'TTS synthesis failed. Please try again later.'}, status=500)

            return Response({'result': 'error', 'msg': 'message_id is required'}, status=400)

        # 模式二：已有消息语音合成模式
        try:
            clean_id = str(message_id).replace('ai-', '')
            # 使用 select_related 一次性连表查出 friend 和 character
            message = Message.objects.select_related('friend__character').filter(
                id=clean_id, 
                friend__me__user=request.user
            ).first()

            if not message:
                return Response({'result': 'error', 'msg': 'Message not found'}, status=404)

            # 已生成过语音则直接返回
            if message.audio_file:
                return Response({
                    'result': 'success',
                    'audio_url': default_storage.url(message.audio_file)
                })

            text = message.output
            if not text:
                return Response({'result': 'error', 'msg': 'Message content is empty'}, status=400)

            character = message.friend.character
            audio_bytes, audio_format = synthesize_audio(
                text, 
                character.voice_id, 
                character.gender or 'female', 
                character=character
            )
            if not audio_bytes:
                return Response({'result': 'error', 'msg': 'Could not synthesize speech'}, status=500)

            # 保存音频文件到存储
            relative_path = f"audio_replies/msg_{uuid.uuid4().hex}.{audio_format}"
            default_storage.save(relative_path, ContentFile(audio_bytes))

            # 仅更新 audio_file 字段
            message.audio_file = relative_path
            message.save(update_fields=['audio_file'])

            return Response({
                'result': 'success',
                'audio_url': default_storage.url(message.audio_file),
                'audio_truncated': False
            })

        except Exception as e:
            logger.exception("TTS synthesis failed for message_id=%s: %s", message_id, e)
            return Response({'result': 'error', 'msg': 'TTS synthesis failed. Please try again later.'}, status=500)
