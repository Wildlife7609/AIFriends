"""
Character domain HTTP contracts: request validation and response serialization.

Follows a strict boundary:
- Input serializers validate request shape (required fields, types, lengths, whitespace).
- Business rules that depend on DB state or ownership (e.g. ownership check, legacy
  over-limit lore preservation, image decoding) live in `web.services.character_service`.
"""
from rest_framework import serializers
from web.models.character import LORE_MAX_CHARS, LORE_TOO_LONG_MSG


# -- Helpers -------------------------------------------------------------------

def parse_input(serializer_cls, data) -> dict:
    """Validate incoming request data and return `validated_data`, or raise DRF ValidationError."""
    serializer = serializer_cls(data=data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class OptionalBooleanField(serializers.BooleanField):
    """
    BooleanField safe for partial updates over multipart/form-data.

    DRF's default BooleanField treats missing keys in Django QueryDicts as `False`
    (HTML checkbox semantics), which would silently overwrite omitted fields on update.
    """

    def get_value(self, dictionary):
        return dictionary.get(self.field_name, serializers.empty)


class OptionalNonBlankCharField(serializers.CharField):
    """
    CharField for partial updates over multipart/form-data: omitted keys are skipped,
    while explicitly sent empty strings still trigger `blank` validation instead of
    being silently dropped by DRF's HTML-input handling.
    """

    def get_value(self, dictionary):
        return dictionary.get(self.field_name, serializers.empty)


class ForgivingOffsetField(serializers.Field):
    """Pagination offset query param: coerces invalid or negative values to 0."""

    def to_internal_value(self, data):
        try:
            return max(0, int(data))
        except (ValueError, TypeError):
            return 0

    def to_representation(self, value):
        return value


_CHARACTER_ID_ERRORS = {
    'required': 'Character ID is required.',
    'null': 'Character ID is required.',
    'invalid': 'Character ID must be a valid integer.',
    'min_value': 'Character ID must be a valid integer.',
}


# -- Requests ------------------------------------------------------------------

class _CharacterOptionalFields(serializers.Serializer):
    """Shared optional fields for both character creation and partial update (no defaults)."""

    preview_image = serializers.FileField(required=False, allow_null=True, allow_empty_file=True)
    greeting = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=500,
        trim_whitespace=True,
        error_messages={'max_length': 'Greeting must be at most 500 characters.'},
    )
    tags = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=500,
        trim_whitespace=True,
        error_messages={'max_length': 'Tags must be at most 500 characters.'},
    )
    voice_id = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=100,
        trim_whitespace=True,
        error_messages={'max_length': 'Voice ID must be at most 100 characters.'},
    )
    gender = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=10,
        trim_whitespace=True,
        error_messages={'max_length': 'Gender must be at most 10 characters.'},
    )
    prompt = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=100_000,
        trim_whitespace=True,
        error_messages={'max_length': 'Prompt must be at most 100,000 characters.'},
    )
    image_prompt = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True)
    style = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True)
    pace = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True)
    accent = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True)


class CharacterCreateInput(_CharacterOptionalFields):
    name = serializers.CharField(
        max_length=50,
        trim_whitespace=True,
        error_messages={
            'required': 'Name is required.',
            'blank': 'Name is required.',
            'max_length': 'Name must be at most 50 characters.',
        },
    )
    profile = serializers.CharField(
        max_length=500,
        trim_whitespace=True,
        error_messages={
            'required': 'Profile is required.',
            'blank': 'Profile is required.',
            'max_length': 'Profile must be at most 500 characters.',
        },
    )
    # Placed before photo/background_image so oversized lore takes precedence in the primary error message
    lore_text = serializers.CharField(
        required=False,
        allow_blank=True,
        default='',
        max_length=LORE_MAX_CHARS,
        trim_whitespace=True,
        error_messages={'max_length': LORE_TOO_LONG_MSG},
    )
    photo = serializers.FileField(
        allow_empty_file=True,
        error_messages={
            'required': 'Photo is required.',
            'invalid': 'Photo is required.',
        },
    )
    background_image = serializers.FileField(
        allow_empty_file=True,
        error_messages={
            'required': 'Background image is required.',
            'invalid': 'Background image is required.',
        },
    )
    is_public = serializers.BooleanField(required=False, default=False)


class CharacterUpdateInput(_CharacterOptionalFields):
    character_id = serializers.IntegerField(min_value=1, error_messages=_CHARACTER_ID_ERRORS)
    name = OptionalNonBlankCharField(
        required=False,
        max_length=50,
        trim_whitespace=True,
        error_messages={
            'blank': 'Name is required.',
            'max_length': 'Name must be at most 50 characters.',
        },
    )
    profile = OptionalNonBlankCharField(
        required=False,
        max_length=500,
        trim_whitespace=True,
        error_messages={
            'blank': 'Profile is required.',
            'max_length': 'Profile must be at most 500 characters.',
        },
    )
    photo = serializers.FileField(required=False, allow_null=True, allow_empty_file=True)
    background_image = serializers.FileField(required=False, allow_null=True, allow_empty_file=True)
    is_public = OptionalBooleanField(required=False)
    # Length limit on update is checked in character_service so unchanged legacy over-limit lore is preserved
    lore_text = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True)


class CharacterGetSingleQuery(serializers.Serializer):
    character_id = serializers.IntegerField(min_value=1, error_messages=_CHARACTER_ID_ERRORS)
    only_status = serializers.BooleanField(required=False, default=False)


class CharacterListQuery(serializers.Serializer):
    # Kept as CharField so non-numeric/non-existent user_id resolves to 404 in character_service
    user_id = serializers.CharField(
        trim_whitespace=True,
        error_messages={
            'required': 'user_id is required.',
            'blank': 'user_id is required.',
        },
    )
    items_count = ForgivingOffsetField(required=False, default=0)


class CharacterRemoveInput(serializers.Serializer):
    character_id = serializers.IntegerField(min_value=1, error_messages=_CHARACTER_ID_ERRORS)


class CharacterPreviewImageInput(serializers.Serializer):
    image_prompt = serializers.CharField(
        trim_whitespace=True,
        error_messages={
            'required': 'Image prompt is required for preview.',
            'blank': 'Image prompt is required for preview.',
        },
    )


# -- Responses -----------------------------------------------------------------

def character_card_to_dict(character) -> dict:
    return character.to_card_dict()


def character_status_to_dict(character, lore_status: str, lore_error: str) -> dict:
    return {
        'id': character.id,
        'lore_status': lore_status,
        'lore_error': lore_error,
    }


def character_detail_to_dict(character, lore_status: str, lore_error: str) -> dict:
    detail = getattr(character, 'detail', None)
    return {
        'id': character.id,
        'name': character.name,
        'photo': character.photo_url,
        'background_image': character.background_image_url,
        'is_public': character.is_public,
        'greeting': character.greeting,
        'profile': character.profile,
        'tags': character.tags,
        'voice_id': character.voice_id,
        'gender': character.gender,
        'lore_status': lore_status,
        'lore_error': lore_error,
        'tts_preset': character.tts_preset or {},
        'prompt': detail.prompt if detail else '',
        'lore_text': detail.lore_text if detail else '',
        'image_prompt': detail.image_prompt if detail else '',
        'preview_image': detail.preview_image_url if detail else '',
    }
