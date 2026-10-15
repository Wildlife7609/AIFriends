import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.models.friend import Friend
from web.models.character import Character
from web.models.user import UserProfile

logger = logging.getLogger('django')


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

            character = Character.objects.select_related('author__user').filter(id=character_id).first()
            if not character:
                return Response({
                    'result': False,
                    'msg': 'Character not found.'
                }, status=404)

            user_profile, _ = UserProfile.objects.get_or_create(user=request.user)

            # Private characters can only be added by their author; existing friendships stay accessible.
            # Respond as "not found" so private character ids can't be probed.
            if not (character.is_public
                    or character.author_id == user_profile.id
                    or Friend.objects.filter(me=user_profile, character=character).exists()):
                return Response({
                    'result': False,
                    'msg': 'Character not found.'
                }, status=404)

            friend, created = Friend.objects.get_or_create(
                me=user_profile,
                character=character
            )

            return Response({
                'result': True,
                'created': created,
                'msg': 'Friend added!' if created else 'Already friends.',
                'data': {
                    'friend_id': friend.id,
                    'message_count': friend.message_count,
                    'character': character.to_card_dict()
                }
            })

        except Exception as e:
            logger.error("FriendGetOrCreate exception: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': 'An internal server error occurred while connecting with friend. Please try again later.'
            }, status=500)

