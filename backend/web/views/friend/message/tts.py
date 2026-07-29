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

        # Clean/Validate message_id: check if it's undefined, None or empty
        if message_id and str(message_id).strip() in ('', 'None', 'undefined'):
            message_id = None

        if not message_id:
            if text and voice_id:
                try:
                    audio_truncated = False

                    # Accept optional TTS style config from audition request
                    tts_config = {}
                    style = request.data.get('style', '')
                    pace = request.data.get('pace', '')
                    accent = request.data.get('accent', '')
                    if style or pace or accent:
                        tts_config = {'style': style, 'pace': pace, 'accent': accent}

                    audio_bytes, audio_format = synthesize_audio(
                        text, voice_id, gender, tts_config=tts_config or None
                    )
                    if not audio_bytes:
                        return Response({'result': 'error', 'msg': 'Could not synthesize speech'}, status=500)

                    audio_b64 = base64.b64encode(audio_bytes).decode('utf-8')
                    return Response({
                        'result': 'success',
                        'audio': audio_b64,
                        'format': audio_format,
                        'audio_truncated': audio_truncated
                    })
                except Exception as e:
                    logger.error("TTS synthesis audition exception: %s", e, exc_info=True)
                    return Response({'result': 'error', 'msg': 'TTS synthesis failed. Please try again later.'}, status=500)
            return Response({'result': 'error', 'msg': 'message_id is required'}, status=400)
            
        try:
            # Strip 'ai-' prefix if it exists (frontend might prefix ID to distinguish UI elements)
            clean_id = str(message_id).replace('ai-', '')
            message = Message.objects.get(id=clean_id, friend__me__user=request.user)
        except Message.DoesNotExist:
            return Response({'result': 'error', 'msg': 'Message not found'}, status=404)
            
        # If the audio file is already generated, return its URL directly
        if message.audio_file:
            audio_url = default_storage.url(message.audio_file)
            return Response({
                'result': 'success',
                'audio_url': audio_url
            })
            
        text = message.output
        if not text:
            return Response({'result': 'error', 'msg': 'Message content is empty'}, status=400)
            
        character = message.friend.character
        voice_id = character.voice_id
        gender = character.gender or 'female'
        
        try:
            audio_truncated = False

            # Generate the audio bytes
            audio_bytes, audio_format = synthesize_audio(text, voice_id, gender, friend=message.friend)
            if not audio_bytes:
                return Response({'result': 'error', 'msg': 'Could not synthesize speech'}, status=500)
                
            # Save the file to disk
            import uuid
            filename = f"msg_{uuid.uuid4().hex}.{audio_format}"
            relative_path = f"audio_replies/{filename}"
            default_storage.save(relative_path, ContentFile(audio_bytes))

            # Save path in DB
            message.audio_file = relative_path
            message.save()

            audio_url = default_storage.url(message.audio_file)
            return Response({
                'result': 'success',
                'audio_url': audio_url,
                'audio_truncated': audio_truncated
            })
            
        except Exception as e:
            logger.exception("TTS synthesis failed for message_id=%s: %s", message_id, e)
            return Response({'result': 'error', 'msg': 'TTS synthesis failed. Please try again later.'}, status=500)
