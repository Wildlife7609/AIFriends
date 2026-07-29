from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.models.friend import Friend


class FriendGetListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            items_count = int(request.query_params.get('items_count', 0))
            friends_raw = (
                Friend.objects
                .filter(me__user=request.user)
                .select_related('character', 'character__author', 'character__author__user')
                .order_by('-last_chat_time', '-create_time')[items_count: items_count + 20]
            )

            data = []
            for friend in friends_raw:
                character = friend.character
                author = character.author
                data.append({
                    'friend_id': friend.id,
                    'memory': friend.memory,
                    'last_chat_time': friend.last_chat_time,
                    'create_time': friend.create_time,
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
                        'author': {
                            'id': author.user.id,
                            'username': author.user.username,
                            'photo': author.photo.url if author.photo else '',
                        }
                    }
                })

            return Response({
                'result': True,
                'msg': 'Success',
                'data': data
            })

        except Exception as e:
            import logging
            logging.getLogger('django').error("FriendGetList exception: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': 'An internal server error occurred while retrieving friends list. Please try again later.'
            }, status=500)
