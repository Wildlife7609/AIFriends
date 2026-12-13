import logging
from django.db import transaction
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.models.character import Character, CharacterDetail, LORE_MAX_CHARS, LORE_TOO_LONG_MSG
from web.services import lore_service
from web.utils.uploads import AVATAR_SIDE, BACKGROUND_SIDE, PREVIEW_SIDE, InvalidUpload, cleaned_upload

logger = logging.getLogger('django')

class CharacterCreateView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request):
        try:
            # 1. Required fields validation
            name = request.data.get('name', '').strip()[:50]
            profile = request.data.get('profile', '').strip()[:500]
            # 背景资料超长就直接拒绝，不再去处理上传的图片
            lore_text = request.data.get('lore_text', '').strip()
            if len(lore_text) > LORE_MAX_CHARS:
                return Response({'result': False, 'msg': LORE_TOO_LONG_MSG}, status=400)
            # 只接受真正的图片，重新保存为 JPEG/PNG（见 web/utils/uploads.py）
            photo = cleaned_upload(request, 'photo', 'Photo', AVATAR_SIDE)
            background_image = cleaned_upload(request, 'background_image', 'Background image', BACKGROUND_SIDE)
            preview_image = cleaned_upload(request, 'preview_image', 'Preview image', PREVIEW_SIDE)

            required_checks = [
                (name, 'Name is required.'),
                (photo, 'Photo is required.'),
                (background_image, 'Background image is required.'),
                (profile, 'Profile is required.'),
            ]
            for val, msg in required_checks:
                if not val:
                    return Response({'result': False, 'msg': msg}, status=400)

            # 2. Get UserProfile
            user_profile = getattr(request.user, 'userprofile', None)
            if not user_profile:
                return Response({'result': False, 'msg': 'User profile not found.'}, status=404)

            # 3. Parse optional parameters
            is_public = str(request.data.get('is_public', '')).lower() == 'true'
            tts_preset = {}
            for field in ['style', 'pace', 'accent']:
                val = request.data.get(field, '').strip()
                if val:
                    tts_preset[field] = val

            # 4. Create Character
            character = Character.objects.create(
                author=user_profile,
                name=name,
                photo=photo,
                background_image=background_image,
                is_public=is_public,
                greeting=request.data.get('greeting', '').strip()[:500],
                profile=profile,
                tags=request.data.get('tags', '').strip()[:500],
                voice_id=request.data.get('voice_id', '').strip()[:100],
                gender=request.data.get('gender', 'female').strip()[:10],
                tts_preset=tts_preset,
            )

            # 5. Create CharacterDetail
            CharacterDetail.objects.create(
                character=character,
                prompt=request.data.get('prompt', '').strip(),
                lore_text=lore_text,
                image_prompt=request.data.get('image_prompt', '').strip(),
                preview_image=preview_image,
            )

            # 6. Index the lore in the background (the task is enqueued in this transaction, so it only runs if the
            # character is actually saved)
            if lore_text:
                lore_service.schedule_indexing(character.id)

            return Response({
                'result': True,
                'msg': 'Character created successfully!',
                'data': {
                    'id': character.id
                }
            })

        except InvalidUpload as e:
            return Response({'result': False, 'msg': e.msg}, status=400)
        except Exception as e:
            logger.error("CreateCharacter exception: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': 'An internal server error occurred while creating character. Please try again later.'
            }, status=500)
