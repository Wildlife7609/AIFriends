import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from django.db.models import Q
from web.models.character import Character

logger = logging.getLogger('django')


class HomepageIndexView(APIView):
    def get(self, request):
        try:
            try:
                items_count = max(0, int(request.query_params.get('items_count', 0)))
            except (ValueError, TypeError):
                items_count = 0

            search_query = request.query_params.get('search_query', '').strip()
            queryset = Character.objects.filter(is_public=True)
            if search_query:
                queryset = queryset.filter(
                    Q(name__icontains=search_query) | Q(profile__icontains=search_query)
                )

            characters_raw = (
                queryset
                .select_related('author__user')
                .order_by('-id')[items_count: items_count + 20]
            )

            data = [character.to_card_dict() for character in characters_raw]

            return Response({
                'result': True,
                'msg': 'Success',
                'data': data
            })

        except Exception as e:
            logger.error("HomepageIndex exception: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': 'An internal server error occurred while retrieving homepage data. Please try again later.'
            }, status=500)