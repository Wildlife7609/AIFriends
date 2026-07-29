from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.models.character import Character, CharacterDetail
from django.utils.timezone import now

class CharacterUpdateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            # 1. Get Character ID
            character_id = request.data.get('character_id')
            if not character_id:
                return Response({
                    'result': False,
                    'msg': 'Character ID is required.'
                }, status=400)

            # 2. Find Character and Verify Ownership
            try:
                character = Character.objects.get(id=character_id, author__user=request.user)
            except Character.DoesNotExist:
                return Response({
                    'result': False,
                    'msg': 'Character not found or you do not have permission to edit it.'
                }, status=404)

            # 3. Get-or-create the detail row (safe for older characters without a detail record)
            detail, _ = CharacterDetail.objects.get_or_create(character=character)

            # 4. Update Character Text Fields (only if provided in request)
            if 'name' in request.data:
                character.name = request.data.get('name', '').strip()

            if 'profile' in request.data:
                character.profile = request.data.get('profile', '').strip()[:100000]

            if 'greeting' in request.data:
                character.greeting = request.data.get('greeting', '').strip()[:500]

            if 'tags' in request.data:
                character.tags = request.data.get('tags', '').strip()[:500]

            if 'voice_id' in request.data:
                character.voice_id = request.data.get('voice_id', '').strip()[:100]

            if 'gender' in request.data:
                character.gender = request.data.get('gender', 'female').strip()[:10]

            if 'model_provider' in request.data:
                character.model_provider = request.data.get('model_provider', 'gemini').strip()[:50]

            if 'is_public' in request.data:
                is_public_raw = request.data.get('is_public')
                character.is_public = str(is_public_raw).lower() == 'true'

            # Update Character tts_preset dictionary
            if character.tts_preset is None:
                character.tts_preset = {}
            for field in ['style', 'pace', 'accent']:
                if field in request.data:
                    character.tts_preset[field] = request.data.get(field, '').strip()

            # 5. Update CharacterDetail fields (large text fields)
            if 'prompt' in request.data:
                detail.prompt = request.data.get('prompt', '').strip()
                detail.save(update_fields=['prompt'])

            if 'image_prompt' in request.data:
                detail.image_prompt = request.data.get('image_prompt', '').strip()
                detail.save(update_fields=['image_prompt'])

            lore_changed = False
            if 'lore_text' in request.data:
                new_lore = request.data.get('lore_text', '').strip()
                if detail.lore_text != new_lore or character.lore_status == 'failed':
                    detail.lore_text = new_lore
                    detail.save(update_fields=['lore_text'])
                    character.lore_status = 'pending'
                    lore_changed = True

            # 6. Update File Fields (only if new files are uploaded)
            if 'photo' in request.FILES:
                character.photo = request.FILES.get('photo')

            if 'background_image' in request.FILES:
                character.background_image = request.FILES.get('background_image')

            if 'preview_image' in request.FILES:
                detail.preview_image = request.FILES.get('preview_image')
                detail.save(update_fields=['preview_image'])

            # 7. Update timestamp and save Character
            character.update_time = now()
            character.save()

            if lore_changed:
                from web.utils.vector_db import index_character_lore
                index_character_lore(character.id, detail.lore_text)

            return Response({
                'result': True,
                'msg': 'Character updated successfully!',
                'data': {
                    'id': character.id
                }
            })

        except Exception as e:
            import logging
            logging.getLogger('django').error("UpdateCharacter exception: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': 'An internal server error occurred while updating character. Please try again later.'
            }, status=500)
