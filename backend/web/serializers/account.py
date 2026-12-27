"""
Account, profile, Gemini key, and background domain HTTP contracts.

Input serializers validate request shape (required fields, choices, ranges, lengths).
Business rules that depend on DB state, passwords, or external APIs live in
`web.services.account_service`.
"""
from rest_framework import serializers
from web.models.user import UserGeminiKey
from web.serializers.common import OptionalChoiceField
from web.utils.backgrounds import DESCRIPTION_MAX, PRESETS, QUALITIES, STYLES, VEIL_MAX, VEIL_MIN


# -- Custom Fields -------------------------------------------------------------

class OptionalVeilField(serializers.Field):
    """
    Nullable integer field for background veil partial updates.
    - Omitted key -> serializers.empty (do not modify)
    - None or ''  -> None (reset to preset default)
    - int in [VEIL_MIN, VEIL_MAX] -> int
    """

    def __init__(self, **kwargs):
        kwargs.setdefault('allow_null', True)
        super().__init__(**kwargs)

    def get_value(self, dictionary):
        return dictionary.get(self.field_name, serializers.empty)

    def to_internal_value(self, data):
        if data in (None, ''):
            return None
        if isinstance(data, bool):
            raise serializers.ValidationError('Veil must be a number.')
        try:
            value = int(data)
        except (TypeError, ValueError):
            raise serializers.ValidationError('Veil must be a number.')
        if not VEIL_MIN <= value <= VEIL_MAX:
            raise serializers.ValidationError(f'Veil must be between {VEIL_MIN} and {VEIL_MAX}.')
        return value

    def to_representation(self, value):
        return value


# -- Requests ------------------------------------------------------------------

class LoginInput(serializers.Serializer):
    username = serializers.CharField(
        trim_whitespace=True,
        error_messages={
            'required': 'Please fill in your username.',
            'blank': 'Please fill in your username.',
        },
    )
    password = serializers.CharField(
        trim_whitespace=False,
        error_messages={
            'required': 'Please fill in your password.',
            'blank': 'Please fill in your password.',
        },
    )

    def validate_password(self, value):
        if value != value.strip():
            raise serializers.ValidationError('Password cannot start or end with spaces.')
        return value


class RegisterInput(serializers.Serializer):
    username = serializers.CharField(
        trim_whitespace=True,
        error_messages={
            'required': 'Please fill in your username.',
            'blank': 'Please fill in your username.',
        },
    )
    password = serializers.CharField(
        trim_whitespace=False,
        error_messages={
            'required': 'Please fill in your password.',
            'blank': 'Please fill in your password.',
        },
    )


class ChangePasswordInput(serializers.Serializer):
    old_password = serializers.CharField(
        trim_whitespace=False,
        error_messages={
            'required': 'Please enter your current password.',
            'blank': 'Please enter your current password.',
        },
    )
    new_password = serializers.CharField(
        trim_whitespace=False,
        error_messages={
            'required': 'Please enter a new password.',
            'blank': 'Please enter a new password.',
        },
    )

    def validate_old_password(self, value):
        if value != value.strip():
            raise serializers.ValidationError('Password cannot start or end with spaces.')
        return value


class SetPasswordInput(serializers.Serializer):
    new_password = serializers.CharField(
        trim_whitespace=False,
        error_messages={
            'required': 'Please enter a new password.',
            'blank': 'Please enter a new password.',
        },
    )


class DeleteAccountInput(serializers.Serializer):
    password = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        trim_whitespace=False,
        default='',
    )
    username_confirmation = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        trim_whitespace=True,
        default='',
    )


class ProfileUpdateInput(serializers.Serializer):
    username = serializers.CharField(
        trim_whitespace=True,
        error_messages={
            'required': 'Username is required',
            'blank': 'Username is required',
        },
    )
    profile = serializers.CharField(
        trim_whitespace=True,
        error_messages={
            'required': 'Profile is required',
            'blank': 'Profile is required',
        },
    )
    photo = serializers.FileField(required=False, allow_null=True, allow_empty_file=True)


class GeminiKeyInput(serializers.Serializer):
    # Format checks stay in account_service so invalid keys return ErrorCode.GEMINI_KEY_INVALID
    api_key = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        default='',
        trim_whitespace=True,
    )


class BackgroundUpdateInput(serializers.Serializer):
    image = serializers.FileField(required=False, allow_null=True, allow_empty_file=True)
    preset = OptionalChoiceField(
        choices=list(PRESETS),
        required=False,
        error_messages={'invalid_choice': 'Unknown background.'},
    )
    veil = OptionalVeilField(required=False)


class BackgroundGenerateInput(serializers.Serializer):
    style = serializers.ChoiceField(
        choices=list(STYLES),
        error_messages={
            'required': 'Pick a style first.',
            'invalid_choice': 'Pick a style first.',
        },
    )
    description = serializers.CharField(
        required=False,
        allow_blank=True,
        default='',
        max_length=DESCRIPTION_MAX,
        trim_whitespace=True,
        error_messages={
            'max_length': f'Keep the description under {DESCRIPTION_MAX} characters.',
        },
    )
    quality = serializers.ChoiceField(
        choices=list(QUALITIES),
        required=False,
        default='fast',
        error_messages={'invalid_choice': 'Pick Fast or HD.'},
    )

    def validate(self, attrs):
        if attrs['style'] == 'any' and not attrs.get('description'):
            raise serializers.ValidationError({
                'description': ['Describe what to draw, or pick a style.'],
            })
        return attrs


# -- Responses -----------------------------------------------------------------

def gemini_key_status_to_dict(record: UserGeminiKey | None) -> dict:
    """Never include the key itself: only whether one is set and its last 4 characters."""
    if not record:
        return {'has_key': False, 'key_hint': '', 'update_time': None}
    return {'has_key': True, 'key_hint': record.key_hint, 'update_time': record.update_time}


def delete_account_summary_to_dict(characters_count: int, others_chats_count: int) -> dict:
    return {'characters': characters_count, 'others_chats': others_chats_count}
