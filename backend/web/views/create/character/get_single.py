import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.models.character import Character

logger = logging.getLogger('django')

class CharacterGetSingleView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            character_id = request.query_params.get('character_id')
            if not character_id:
                return Response({'result': False, 'msg': 'Character ID is required.'}, status=400)

            # 1. Query Character (conditional select_related based on only_status)
            only_status = request.query_params.get('only_status') == 'true'
            queryset = Character.objects.filter(id=character_id, author__user=request.user)
            if not only_status:
                queryset = queryset.select_related('detail')

            character = queryset.first()
            if not character:
                return Response({
                    'result': False,
                    'msg': 'Character not found or you do not have permission to view it.'
                }, status=404)

            # 2. Return status only if requested
            if only_status:
                return Response({
                    'result': True,
                    'msg': 'Success',
                    'data': {
                        'id': character.id,
                        'lore_status': character.lore_status,
                        'lore_error': character.lore_error,
                    }
                })

            # 3. Extract details cleanly without repetitive inline conditionals
            detail = getattr(character, 'detail', None)
            data = {
                'id': character.id,
                'name': character.name,
                'photo': character.photo.url if character.photo else '',
                'background_image': character.background_image.url if character.background_image else '',
                'is_public': character.is_public,
                'greeting': character.greeting,
                'profile': character.profile,
                'tags': character.tags,
                'voice_id': character.voice_id,
                'gender': character.gender,
                'lore_status': character.lore_status,
                'lore_error': character.lore_error,
                'tts_preset': character.tts_preset or {},
                'prompt': detail.prompt if detail else '',
                'lore_text': detail.lore_text if detail else '',
                'image_prompt': detail.image_prompt if detail else '',
                'preview_image': detail.preview_image.url if (detail and detail.preview_image) else '',
            }

            return Response({
                'result': True,
                'msg': 'Success',
                'data': data
            })

        except Exception as e:
            logger.error("CharacterGetSingle exception: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': 'An internal server error occurred while retrieving character details. Please try again later.'
            }, status=500)
