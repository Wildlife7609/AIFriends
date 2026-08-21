import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from web.models.character import Character
from web.models.user import UserProfile

logger = logging.getLogger('django')
PAGE_SIZE = 10

class CharacterGetListView(APIView):
    def get(self, request):
        try:
            # 1. Check if user_id is provided
            user_id = request.query_params.get('user_id')
            if not user_id:
                return Response({'result': False, 'msg': 'user_id is required.'}, status=400)

            # 2. Fetch UserProfile with User in a single JOIN query
            try:
                user_profile = UserProfile.objects.select_related('user').get(user_id=user_id)
                user = user_profile.user
            except (UserProfile.DoesNotExist, ValueError):
                return Response({'result': False, 'msg': 'User not found.'}, status=404)

            # 3. Handle pagination offset
            try:
                items_count = max(0, int(request.query_params.get('items_count', 0)))
            except (ValueError, TypeError):
                items_count = 0

            # 4. Fetch characters with limit and offset (10 items per page)
            character_raw = Character.objects.filter(
                author=user_profile
            ).order_by('-id')[items_count : items_count + PAGE_SIZE]

            # 5. Pre-construct author info to avoid redundant access in loop
            author_photo_url = user_profile.photo.url if user_profile.photo else ''
            author_info = {
                'id': user.id,
                'username': user.username,
                'photo': author_photo_url,
            }

            # 6. Serialize data
            data = [
                {
                    'id': character.id,
                    'name': character.name,
                    'photo': character.photo.url if character.photo else '',
                    'background_image': character.background_image.url if character.background_image else '',
                    'profile': character.profile,
                    'greeting': character.greeting,
                    'tags': character.tags,
                    'chat_count': character.chat_count,
                    'is_public': character.is_public,
                    'voice_id': character.voice_id,
                    'gender': character.gender,
                    'create_time': character.create_time,
                    'author': author_info,
                }
                for character in character_raw
            ]

            return Response({
                'result': True,
                'msg': 'Success',
                'user_profile': {
                    'user_id': user.id,
                    'username': user.username,
                    'photo': author_photo_url,
                    'profile': user_profile.profile,
                },
                'data': data
            })
        except Exception as e:
            logger.error("CharacterGetList exception: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': 'An internal server error occurred while retrieving characters. Please try again later.'
            }, status=500)
