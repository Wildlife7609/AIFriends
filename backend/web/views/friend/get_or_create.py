from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.models.friend import Friend
from web.models.character import Character
from web.models.user import UserProfile
from django.utils.timezone import now


class FriendGetOrCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            character_id = request.data.get('character_id')
            if not character_id:
                return Response({
                    'result': False,
                    'msg': 'character_id is required.'
                })

            user_profile = UserProfile.objects.get(user=request.user)

            try:
                character = Character.objects.get(id=character_id)
            except Character.DoesNotExist:
                return Response({
                    'result': False,
                    'msg': 'Character not found.'
                })

            from web.utils.tts import (
                DEFAULT_TTS_SCENE,
                DEFAULT_TTS_STYLE,
                DEFAULT_TTS_PACE,
                DEFAULT_TTS_ACCENT,
                DEFAULT_TTS_BREATHINESS,
                DEFAULT_TTS_EMOTIONAL_ARC,
                DEFAULT_TTS_VOCAL_TEXTURE
            )
            
            preset = character.tts_preset or {}
            initial_config = {
                "scene": preset.get("scene") or DEFAULT_TTS_SCENE,
                "style": preset.get("style") or DEFAULT_TTS_STYLE,
                "pace": preset.get("pace") or DEFAULT_TTS_PACE,
                "accent": preset.get("accent") or DEFAULT_TTS_ACCENT,
                "breathiness": preset.get("breathiness") or DEFAULT_TTS_BREATHINESS,
                "emotional_arc": preset.get("emotional_arc") or DEFAULT_TTS_EMOTIONAL_ARC,
                "vocal_texture": preset.get("vocal_texture") or DEFAULT_TTS_VOCAL_TEXTURE,
            }
            
            friend, created = Friend.objects.get_or_create(
                me=user_profile,
                character=character,
                defaults={"tts_config": initial_config}
            )
            
            # 老用户兼容性补充初始化（防脏数据与字段缺失）
            if not created and not friend.tts_config:
                friend.tts_config = initial_config
                friend.save(update_fields=['tts_config'])

            # History is loaded separately via get_history API, returning empty list to save DB queries
            messages_list = []

            return Response({
                'result': True,
                'created': created,
                'msg': 'Friend added!' if created else 'Already friends.',
                'data': {
                    'friend_id': friend.id,
                    'memory': friend.memory,
                    'last_chat_time': friend.last_chat_time,
                    'create_time': friend.create_time,
                    'messages': messages_list,
                    'character': {
                        'id': character.id,
                        'name': character.name,
                        'photo': character.photo.url if character.photo else '',
                        'background_image': character.background_image.url if character.background_image else '',
                        'profile': character.profile,
                        'greeting': character.greeting,
                        'tags': character.tags,
                        'chat_count': character.chat_count,
                        'is_public': character.is_public,
                        'model_provider': character.model_provider,
                        'voice_id': character.voice_id,
                        'gender': character.gender,
                    }
                }
            })

        except Exception as e:
            return Response({
                'result': False,
                'msg': str(e)
            })
