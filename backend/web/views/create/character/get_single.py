from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.models.character import Character

class CharacterGetSingleView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            character_id = request.query_params.get('character_id')
            if not character_id:
                return Response({
                    'result': False,
                    'msg': 'Character ID is required.'
                }, status=400)

            try:
                # Use select_related to fetch CharacterDetail in a single JOIN query
                character = Character.objects.select_related('detail').get(
                    id=character_id,
                    author__user=request.user
                )
            except Character.DoesNotExist:
                return Response({
                    'result': False,
                    'msg': 'Character not found or you do not have permission to view it.'
                }, status=404)

            if request.query_params.get('only_status') == 'true':
                return Response({
                    'result': True,
                    'msg': 'Success',
                    'data': {
                        'id': character.id,
                        'lore_status': character.lore_status,
                        'lore_error': character.lore_error,
                    }
                })

            # Access large text fields via the detail OneToOne relation
            detail = getattr(character, 'detail', None)
            data = {
                'id': character.id,
                'name': character.name,
                'photo': character.photo.url if character.photo else '',
                'prompt': detail.prompt if detail else '',
                'background_image': character.background_image.url if character.background_image else '',
                'is_public': character.is_public,
                'greeting': character.greeting,
                'profile': character.profile,
                'tags': character.tags,
                'voice_id': character.voice_id,
                'gender': character.gender,
                'lore_text': detail.lore_text if detail else '',
                'image_prompt': detail.image_prompt if detail else '',
                'preview_image': detail.preview_image.url if detail and detail.preview_image else '',
                'lore_status': character.lore_status,
                'lore_error': character.lore_error,
                'tts_preset': character.tts_preset or {},
            }

            return Response({
                'result': True,
                'msg': 'Success',
                'data': data
            })

        except Exception as e:
            import logging
            logging.getLogger('django').error("CharacterGetSingle exception: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': 'An internal server error occurred while retrieving character details. Please try again later.'
            }, status=500)
