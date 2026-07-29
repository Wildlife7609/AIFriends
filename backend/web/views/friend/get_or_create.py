from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.models.friend import Friend
from web.models.character import Character
from web.models.user import UserProfile


class FriendGetOrCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            character_id = request.data.get('character_id')
            if not character_id:
                return Response({
                    'result': False,
                    'msg': 'character_id is required.'
                }, status=400)

            user_profile = UserProfile.objects.get(user=request.user)

            try:
                character = Character.objects.get(id=character_id)
            except Character.DoesNotExist:
                return Response({
                    'result': False,
                    'msg': 'Character not found.'
                }, status=404)

            preset = character.tts_preset or {}
            initial_config = {
                "style": preset.get("style") or "",
                "pace": preset.get("pace") or "",
                "accent": preset.get("accent") or "",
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
            import logging
            logging.getLogger('django').error("FriendGetOrCreate exception: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': 'An internal server error occurred while connecting with friend. Please try again later.'
            }, status=500)
