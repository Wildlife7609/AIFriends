from rest_framework.views import APIView
from rest_framework.response import Response
from web.models.character import Character
from web.models.user import UserProfile
from django.contrib.auth.models import User

class CharacterGetListView(APIView):
    def get(self, request):
        try:
            # 1. Handle pagination offset
            items_count = int(request.query_params.get('items_count', 0))
            
            # 2. Check if user_id is provided
            user_id = request.query_params.get('user_id')
            user = User.objects.get(id=user_id)
            user_profile = UserProfile.objects.get(user=user)
            
            # 3. Fetch characters with limit and offset (20 items per page)
            character_raw = Character.objects.filter(author=user_profile).order_by('-id')[items_count:items_count + 1]
            
            # 4. Serialize data
            data = []
            for character in character_raw:
                author = character.author
                data.append({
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
                    'create_time': character.create_time,
                    'author': {
                        'id': author.user.id,
                        'username': author.user.username,
                        'photo': author.photo.url if author.photo else '',
                    }
                })

            return Response({
                'result': True,
                'msg': 'Success',
                'user_profile': {
                    'user_id': user.id,
                    'username': user.username,
                    'photo': user_profile.photo.url if user_profile.photo else '',
                    'profile': user_profile.profile,
                },
                'data': data
            })
        except Exception as e:
            import logging
            logging.getLogger('django').error("CharacterGetList exception: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': 'An internal server error occurred while retrieving characters. Please try again later.'
            }, status=500)
