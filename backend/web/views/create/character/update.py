import logging
from django.db import transaction
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.models.character import Character, CharacterDetail, LORE_MAX_CHARS, LORE_TOO_LONG_MSG
from web.services import lore_service
from web.tasks import delete_storage_files
from web.utils.uploads import AVATAR_SIDE, BACKGROUND_SIDE, PREVIEW_SIDE, InvalidUpload, cleaned_upload

logger = logging.getLogger('django')

class CharacterUpdateView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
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
            character = Character.objects.select_related('detail').filter(
                id=character_id,
                author__user=request.user
            ).first()

            if not character:
                return Response({
                    'result': False,
                    'msg': 'Character not found or you do not have permission to edit it.'
                }, status=404)

            # 只接受真正的图片，重新保存为 JPEG/PNG（见 web/utils/uploads.py）。在改动任何数据之前检查
            new_photo = cleaned_upload(request, 'photo', 'Photo', AVATAR_SIDE)
            new_background = cleaned_upload(request, 'background_image', 'Background image', BACKGROUND_SIDE)
            new_preview = cleaned_upload(request, 'preview_image', 'Preview image', PREVIEW_SIDE)

            # 背景资料超长时在改动任何数据之前拒绝。只检查新提交的内容：上限出现之前存下的超长资料原样保存不受影响
            if 'lore_text' in request.data:
                submitted_lore = request.data.get('lore_text', '').strip()
                saved_lore = character.detail.lore_text if hasattr(character, 'detail') else ''
                if len(submitted_lore) > LORE_MAX_CHARS and submitted_lore != saved_lore:
                    return Response({'result': False, 'msg': LORE_TOO_LONG_MSG}, status=400)

            # 3. Get-or-create the detail row (safe for older characters without a detail record)
            detail = getattr(character, 'detail', None)
            if not detail:
                detail, _ = CharacterDetail.objects.get_or_create(character=character)

            # 4. Update Character Text Fields (only if provided in request)
            if 'name' in request.data:
                character.name = request.data.get('name', '').strip()[:50]

            if 'profile' in request.data:
                character.profile = request.data.get('profile', '').strip()[:500]

            if 'greeting' in request.data:
                character.greeting = request.data.get('greeting', '').strip()[:500]

            if 'tags' in request.data:
                character.tags = request.data.get('tags', '').strip()[:500]

            if 'voice_id' in request.data:
                character.voice_id = request.data.get('voice_id', '').strip()[:100]

            if 'gender' in request.data:
                character.gender = request.data.get('gender', 'female').strip()[:10]

            if 'is_public' in request.data:
                is_public_raw = request.data.get('is_public')
                character.is_public = str(is_public_raw).lower() == 'true'

            # Update Character tts_preset dictionary
            if character.tts_preset is None:
                character.tts_preset = {}
            for field in ['style', 'pace', 'accent']:
                if field in request.data:
                    character.tts_preset[field] = request.data.get(field, '').strip()

            old_photo = None
            old_background = None
            old_preview = None

            # Update File Fields (only if new files are uploaded)
            if new_photo:
                if character.photo:
                    old_photo = character.photo.name
                character.photo = new_photo

            if new_background:
                if character.background_image:
                    old_background = character.background_image.name
                character.background_image = new_background

            # 5. Update CharacterDetail fields (batched into a single save)
            detail_fields_to_update = []

            if 'prompt' in request.data:
                detail.prompt = request.data.get('prompt', '').strip()
                detail_fields_to_update.append('prompt')

            if 'image_prompt' in request.data:
                detail.image_prompt = request.data.get('image_prompt', '').strip()
                detail_fields_to_update.append('image_prompt')

            if new_preview:
                if detail.preview_image:
                    old_preview = detail.preview_image.name
                detail.preview_image = new_preview
                detail_fields_to_update.append('preview_image')

            lore_changed = False
            if 'lore_text' in request.data:
                new_lore = request.data.get('lore_text', '').strip()
                if lore_service.needs_indexing(character, detail.lore_text, new_lore):
                    detail.lore_text = new_lore
                    detail_fields_to_update.append('lore_text')
                    lore_changed = True

            if detail_fields_to_update:
                detail.save(update_fields=detail_fields_to_update)

            # 6. Save Character (auto_now=True automatically updates update_time)
            character.save()

            # 7. Delete the replaced files in the background. Enqueued in this transaction: if saving fails and rolls
            # back, the task is dropped too and the old files (still in use) are kept
            old_files = [name for name in (old_photo, old_background, old_preview) if name]
            if old_files:
                delete_storage_files.enqueue(old_files)

            # 8. Re-index the lore in the background. Must come after character.save(), which would otherwise write
            # the old lore status back
            if lore_changed:
                lore_service.schedule_indexing(character.id)

            return Response({
                'result': True,
                'msg': 'Character updated successfully!',
                'data': {
                    'id': character.id
                }
            })

        except InvalidUpload as e:
            return Response({'result': False, 'msg': e.msg}, status=400)
        except Exception as e:
            logger.error("UpdateCharacter exception: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': 'An internal server error occurred while updating character. Please try again later.'
            }, status=500)
