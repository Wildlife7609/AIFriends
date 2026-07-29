from rest_framework.views import APIView
from rest_framework.response import Response
from web.models.character import Character
from django.db.models import Q

class HomepageIndexView(APIView):
    def get(self, request):
        try:
            items_count = int(request.query_params.get('items_count', 0))
            search_query = request.query_params.get('search_query', '').strip()
            queryset = Character.objects.filter(is_public=True)
            if search_query:
                queryset = queryset.filter(
                    Q(name__icontains=search_query) | Q(profile__icontains=search_query)
                )
            characters_raw = queryset.select_related('author', 'author__user').order_by('-id')[items_count: items_count + 20]
            data = []
            for character in characters_raw:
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
                'data': data
            })
        except Exception as e:
            import logging
            logging.getLogger('django').error("HomepageIndex exception: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': 'An internal server error occurred while retrieving homepage data. Please try again later.'
            }, status=500)