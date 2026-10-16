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
from web.utils.gemini_key import GeminiKeyError, get_user_gemini_key, classify_gemini_error

logger = logging.getLogger(__name__)

class MessageTTSView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            # 1. 规范化清洗 message_id
            raw_msg_id = str(request.data.get('message_id', '')).replace('ai-', '').strip()
            message_id = raw_msg_id if raw_msg_id and raw_msg_id not in ('None', 'undefined') else None

            # 模式一：试听（Audition）模式（无 message_id）
            if not message_id:
                text = request.data.get('text')
                voice_id = request.data.get('voice_id')
                if not (text and voice_id):
                    return Response({'result': 'error', 'msg': 'text and voice_id are required for audition'}, status=400)

                gender = request.data.get('gender', 'female')
                tts_config = {k: request.data.get(k, '').strip() for k in ('style', 'pace', 'accent') if request.data.get(k, '').strip()}

                api_key = get_user_gemini_key(request.user)
                audio_bytes, audio_format = synthesize_audio(
                    text, voice_id, gender, tts_config=tts_config or None, api_key=api_key
                )
                if not audio_bytes:
                    return Response({'result': 'error', 'msg': 'Could not synthesize speech'}, status=500)

                return Response({
                    'result': 'success',
                    'audio': base64.b64encode(audio_bytes).decode('utf-8'),
                    'format': audio_format
                })

            # 模式二：已有消息语音合成模式
            message = Message.objects.select_related('friend__character').filter(
                id=message_id, 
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

            if not message.output:
                return Response({'result': 'error', 'msg': 'Message content is empty'}, status=400)

            # 已有语音文件时上面已直接返回，只有需要新合成时才用到用户的 Key
            api_key = get_user_gemini_key(request.user)
            character = message.friend.character
            audio_bytes, audio_format = synthesize_audio(
                message.output,
                character.voice_id,
                character.gender or 'female',
                character=character,
                api_key=api_key,
            )
            if not audio_bytes:
                return Response({'result': 'error', 'msg': 'Could not synthesize speech'}, status=500)

            # 保存音频文件到存储并更新 message
            relative_path = f"audio_replies/msg_{uuid.uuid4().hex}.{audio_format}"
            default_storage.save(relative_path, ContentFile(audio_bytes))

            message.audio_file = relative_path
            message.save(update_fields=['audio_file'])

            return Response({
                'result': 'success',
                'audio_url': default_storage.url(message.audio_file)
            })

        except GeminiKeyError as e:
            return e.to_response()
        except Exception as e:
            key_error = classify_gemini_error(e)
            if key_error:
                return key_error.to_response()
            logger.exception("TTS synthesis failed: %s", e)
            return Response({'result': 'error', 'msg': 'TTS synthesis failed. Please try again later.'}, status=500)
