from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.models.user import UserProfile
from web.models.character import Character, CharacterDetail

class CharacterCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            try:
                user_profile = UserProfile.objects.get(user=request.user)
            except UserProfile.DoesNotExist:
                return Response({
                    'result': False,
                    'msg': 'User profile not found.'
                }, status=404)
            name = request.data.get('name', '').strip()
            profile = request.data.get('profile', '').strip()[:100000]
            is_public_raw = request.data.get('is_public')
            is_public = str(is_public_raw).lower() == 'true' if is_public_raw is not None else False
            prompt = request.data.get('prompt', '').strip()
            greeting = request.data.get('greeting', '').strip()[:500]
            tags = request.data.get('tags', '').strip()[:500]
            voice_id = request.data.get('voice_id', '').strip()[:100]
            gender = request.data.get('gender', 'female').strip()[:10]
            model_provider = request.data.get('model_provider', 'gemini').strip()[:50]
            lore_text = request.data.get('lore_text', '').strip()
            image_prompt = request.data.get('image_prompt', '').strip()


            # File inputs
            photo = request.FILES.get('photo', None)
            background_image = request.FILES.get('background_image', None)
            preview_image = request.FILES.get('preview_image', None)

            if not name:
                return Response({
                    'result': False,
                    'msg': 'Name is required.'
                }, status=400)
            if not photo:
                return Response({
                    'result': False,
                    'msg': 'Photo is required.'
                }, status=400)
            if not background_image:
                return Response({
                    'result': False,
                    'msg': 'Background image is required.'
                }, status=400)
            if not profile:
                return Response({
                    'result': False,
                    'msg': 'Profile is required.'
                }, status=400)

            tts_preset = {
                'style': request.data.get('style', '').strip(),
                'pace': request.data.get('pace', '').strip(),
                'accent': request.data.get('accent', '').strip(),
            }

            character = Character.objects.create(
                author=user_profile,
                name=name,
                photo=photo,
                background_image=background_image,
                is_public=is_public,
                greeting=greeting,
                profile=profile,
                tags=tags,
                voice_id=voice_id,
                gender=gender,
                model_provider=model_provider,
                tts_preset=tts_preset,
            )

            # Create the detail row with large text fields
            CharacterDetail.objects.create(
                character=character,
                prompt=prompt,
                lore_text=lore_text,
                image_prompt=image_prompt,
                preview_image=preview_image,
            )

            # Trigger vector indexing asynchronously
            from web.utils.vector_db import index_character_lore
            index_character_lore(character.id, lore_text)

            return Response({
                'result': True,
                'msg': 'Character created successfully!',
                'data': {
                    'id': character.id
                }
            })
        except Exception as e:
            import logging
            logging.getLogger('django').error("CreateCharacter exception: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': 'An internal server error occurred while creating character. Please try again later.'
            }, status=500)
