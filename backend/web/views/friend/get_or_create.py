from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.models.friend import Friend
from web.models.character import Character
from web.models.user import UserProfile
from web.utils.errors import BadRequestError, NotFoundError


class FriendGetOrCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        character_id = request.data.get('character_id')
        if not character_id:
            raise BadRequestError('character_id is required.')

        character = Character.objects.select_related('author__user').filter(id=character_id).first()
        if not character:
            raise NotFoundError('Character not found.')

        user_profile, _ = UserProfile.objects.get_or_create(user=request.user)

        # Private characters can only be added by their author; existing friendships stay accessible.
        # Respond as "not found" so private character ids can't be probed.
        if not (character.is_public
                or character.author_id == user_profile.id
                or Friend.objects.filter(me=user_profile, character=character).exists()):
            raise NotFoundError('Character not found.')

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
