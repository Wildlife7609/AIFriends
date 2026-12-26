"""
Character domain service.

All character mutations and queries live here and never touch HTTP `request` / `Response`.
Input shape validation is handled by `web.serializers.character`.
"""
import base64
import logging
from django.db import transaction
from django.db.models import Q
from web.models.character import Character, CharacterDetail, LORE_MAX_CHARS, LORE_TOO_LONG_MSG
from web.models.user import UserProfile
from web.services import lore_service
from web.tasks import delete_storage_files
from web.utils.errors import AppError, BadRequestError, ErrorCode, NotFoundError
from web.utils.gemini_key import gemini_client, get_user_gemini_key, translate_gemini_errors
from web.utils.image_models import image_request
from web.utils.uploads import AVATAR_SIDE, BACKGROUND_SIDE, PREVIEW_SIDE, clean_image

logger = logging.getLogger('django')

SPACE_PAGE_SIZE = 10
HOMEPAGE_PAGE_SIZE = 20
TTS_PRESET_FIELDS = ('style', 'pace', 'accent')


@transaction.atomic
def create_character(user, data: dict) -> Character:
    lore_text = data.get('lore_text', '')
    if len(lore_text) > LORE_MAX_CHARS:
        raise BadRequestError(LORE_TOO_LONG_MSG, details={'lore_text': [LORE_TOO_LONG_MSG]})

    # 只接受真正的图片，重新保存为 JPEG/PNG（见 web/utils/uploads.py）
    photo = clean_image(data['photo'], 'Photo', AVATAR_SIDE, field='photo')
    background_image = clean_image(
        data['background_image'], 'Background image', BACKGROUND_SIDE, field='background_image'
    )
    preview_raw = data.get('preview_image')
    preview_image = (
        clean_image(preview_raw, 'Preview image', PREVIEW_SIDE, field='preview_image')
        if preview_raw else None
    )

    user_profile = getattr(user, 'userprofile', None)
    if not user_profile:
        raise NotFoundError('User profile not found.')

    tts_preset = {field: data[field] for field in TTS_PRESET_FIELDS if data.get(field)}

    character = Character.objects.create(
        author=user_profile,
        name=data['name'],
        photo=photo,
        background_image=background_image,
        is_public=data.get('is_public', False),
        greeting=data.get('greeting', ''),
        profile=data['profile'],
        tags=data.get('tags', ''),
        voice_id=data.get('voice_id', ''),
        gender=data.get('gender') or 'female',
        tts_preset=tts_preset,
    )

    CharacterDetail.objects.create(
        character=character,
        prompt=data.get('prompt', ''),
        lore_text=lore_text,
        image_prompt=data.get('image_prompt', ''),
        preview_image=preview_image,
    )

    if lore_text:
        lore_service.schedule_indexing(character.id)

    return character


@transaction.atomic
def update_character(user, data: dict) -> Character:
    character = Character.objects.select_related('detail').filter(
        id=data['character_id'],
        author__user=user,
    ).first()
    if not character:
        raise NotFoundError('Character not found or you do not have permission to edit it.')

    # 在改动任何数据之前检查上传图片与背景资料长度
    new_photo = (
        clean_image(data['photo'], 'Photo', AVATAR_SIDE, field='photo')
        if data.get('photo') else None
    )
    new_background = (
        clean_image(data['background_image'], 'Background image', BACKGROUND_SIDE, field='background_image')
        if data.get('background_image') else None
    )
    new_preview = (
        clean_image(data['preview_image'], 'Preview image', PREVIEW_SIDE, field='preview_image')
        if data.get('preview_image') else None
    )

    if 'lore_text' in data:
        submitted_lore = data['lore_text']
        saved_lore = character.detail.lore_text if hasattr(character, 'detail') else ''
        # 只检查新提交的内容：上限出现之前存下的超长资料原样保存不受影响
        if len(submitted_lore) > LORE_MAX_CHARS and submitted_lore != saved_lore:
            raise BadRequestError(LORE_TOO_LONG_MSG, details={'lore_text': [LORE_TOO_LONG_MSG]})

    detail = getattr(character, 'detail', None)
    if not detail:
        detail, _ = CharacterDetail.objects.get_or_create(character=character)

    for field in ('name', 'profile', 'greeting', 'tags', 'voice_id', 'is_public'):
        if field in data:
            setattr(character, field, data[field])
    if 'gender' in data:
        character.gender = data['gender'] or 'female'

    if character.tts_preset is None:
        character.tts_preset = {}
    for field in TTS_PRESET_FIELDS:
        if field in data:
            character.tts_preset[field] = data[field]

    old_photo = None
    old_background = None
    old_preview = None

    if new_photo:
        if character.photo:
            old_photo = character.photo.name
        character.photo = new_photo

    if new_background:
        if character.background_image:
            old_background = character.background_image.name
        character.background_image = new_background

    detail_fields_to_update = []
    for field in ('prompt', 'image_prompt'):
        if field in data:
            setattr(detail, field, data[field])
            detail_fields_to_update.append(field)

    if new_preview:
        if detail.preview_image:
            old_preview = detail.preview_image.name
        detail.preview_image = new_preview
        detail_fields_to_update.append('preview_image')

    lore_changed = False
    if 'lore_text' in data:
        new_lore = data['lore_text']
        if lore_service.needs_indexing(character, detail.lore_text, new_lore):
            detail.lore_text = new_lore
            detail_fields_to_update.append('lore_text')
            lore_changed = True

    if detail_fields_to_update:
        detail.save(update_fields=detail_fields_to_update)

    character.save()

    old_files = [name for name in (old_photo, old_background, old_preview) if name]
    if old_files:
        delete_storage_files.enqueue(old_files)

    # Must come after character.save(), which would otherwise write the old lore status back
    if lore_changed:
        lore_service.schedule_indexing(character.id)

    return character


def get_character_for_author(user, character_id: int, *, only_status: bool = False):
    queryset = Character.objects.filter(id=character_id, author__user=user)
    if not only_status:
        queryset = queryset.select_related('detail')

    character = queryset.first()
    if not character:
        raise NotFoundError('Character not found or you do not have permission to view it.')

    lore_status, lore_error = lore_service.display_status(character)
    return character, lore_status, lore_error


def list_characters_for_space(viewer, user_id: int | str, items_count: int = 0):
    try:
        user_profile = UserProfile.objects.select_related('user').get(user_id=user_id)
    except (UserProfile.DoesNotExist, ValueError):
        raise NotFoundError('User not found.')

    characters = Character.objects.filter(author=user_profile)
    if viewer.id != user_profile.user_id:
        characters = characters.filter(is_public=True)

    page = list(
        characters
        .select_related('author__user')
        .order_by('-id')[items_count : items_count + SPACE_PAGE_SIZE]
    )
    return user_profile, page


def list_public_characters(items_count: int = 0, search_query: str = '') -> list[Character]:
    queryset = Character.objects.filter(is_public=True)
    if search_query:
        queryset = queryset.filter(
            Q(name__icontains=search_query) | Q(profile__icontains=search_query)
        )
    return list(
        queryset
        .select_related('author__user')
        .order_by('-id')[items_count : items_count + HOMEPAGE_PAGE_SIZE]
    )


def remove_character(user, character_id: int) -> None:
    character = Character.objects.filter(id=character_id, author__user=user).first()
    if not character:
        raise NotFoundError('Character not found or you do not have permission to delete it.')
    # Django signals in web/signals.py clean up chat media, character images, and LanceDB index
    character.delete()


class PreviewGenerationError(AppError):
    status_code = 500
    default_code = ErrorCode.INTERNAL_ERROR


def generate_preview_image(user, image_prompt: str) -> str:
    api_key = get_user_gemini_key(user)
    prompt = f"{image_prompt}, smiling at the camera, portrait photo."
    logger.info("📸 [Image Preview API] Starting preview generation for prompt: '%s'", prompt)

    with translate_gemini_errors():
        client = gemini_client(api_key)
        model, config = image_request()
        response = client.models.generate_content(model=model, contents=prompt, config=config)

    for candidate in getattr(response, 'candidates', []) or []:
        for part in getattr(candidate.content, 'parts', []) or []:
            if part.inline_data and part.inline_data.data:
                encoded = base64.b64encode(part.inline_data.data).decode('utf-8')
                logger.info("✅ [Image Preview API] Successfully generated preview image.")
                return f"data:image/jpeg;base64,{encoded}"

    logger.warning("⚠️ [Image Preview API] API did not return image data.")
    raise PreviewGenerationError('API did not return image data.')
