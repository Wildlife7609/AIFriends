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

            friend, created = Friend.objects.get_or_create(
                me=user_profile,
                character=character
            )

            # Load message history
            messages_list = []
            for m in friend.messages.order_by('create_time'):
                messages_list.append({
                    'id': m.id,
                    'user_message': m.user_message,
                    'output': m.output,
                    'create_time': m.create_time.isoformat()
                })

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
                    }
                }
            })

        except Exception as e:
            return Response({
                'result': False,
                'msg': str(e)
            })
