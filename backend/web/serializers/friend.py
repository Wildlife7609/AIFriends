"""
Friend & Message domain HTTP contracts: request validation and response serialization.

Input serializers validate request shape; ownership checks, chat streaming, ASR/TTS,
and DB queries live in `web.services.friend_service`.
"""
from django.core.files.storage import default_storage
from rest_framework import serializers

from web.serializers.common import ForgivingOffsetField
from web.utils.storage import resolve_image_url


# -- Custom Fields -------------------------------------------------------------

class ForgivingOptionalIntField(serializers.Field):
    """Optional integer query param that coerces invalid or missing values to None."""

    def __init__(self, **kwargs):
        kwargs.setdefault('allow_null', True)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if data in (None, ''):
            return None
        try:
            return int(data)
        except (ValueError, TypeError):
            return None

    def to_representation(self, value):
        return value


class NormalizedMessageIdField(serializers.Field):
    """Strips frontend 'ai-' prefix and treats empty/'None'/'undefined' as None."""

    def __init__(self, **kwargs):
        kwargs.setdefault('allow_null', True)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if data is None:
            return None
        raw = str(data).replace('ai-', '').strip()
        if not raw or raw in ('None', 'undefined'):
            return None
        try:
            value = int(raw)
        except (ValueError, TypeError):
            raise serializers.ValidationError('message_id must be a valid integer.')
        if value < 1:
            raise serializers.ValidationError('message_id must be a valid integer.')
        return value

    def to_representation(self, value):
        return value


def _id_errors(name: str) -> dict:
    return {
        'required': f'{name} is required.',
        'null': f'{name} is required.',
        'invalid': f'{name} must be a valid integer.',
        'min_value': f'{name} must be a valid integer.',
    }


# -- Requests ------------------------------------------------------------------

class FriendListQuery(serializers.Serializer):
    items_count = ForgivingOffsetField(required=False, default=0)


class FriendGetOrCreateInput(serializers.Serializer):
    character_id = serializers.IntegerField(min_value=1, error_messages=_id_errors('character_id'))


class FriendRemoveInput(serializers.Serializer):
    friend_id = serializers.IntegerField(min_value=1, error_messages=_id_errors('friend_id'))


class FriendChatInput(serializers.Serializer):
    friend_id = serializers.IntegerField(min_value=1, error_messages=_id_errors('friend_id'))
    message = serializers.CharField(
        trim_whitespace=True,
        error_messages={
            'required': 'message is required.',
            'blank': 'message is required.',
        },
    )
    voice_enabled = serializers.BooleanField(required=False, default=False)
    photo = serializers.BooleanField(required=False, default=False)
    search = serializers.BooleanField(required=False, default=False)


class GetHistoryQuery(serializers.Serializer):
    friend_id = serializers.IntegerField(min_value=1, error_messages=_id_errors('friend_id'))
    last_message_id = ForgivingOffsetField(required=False, default=0)


class CheckImageQuery(serializers.Serializer):
    parent_message_id = serializers.IntegerField(min_value=1, error_messages=_id_errors('parent_message_id'))


class ASRQuery(serializers.Serializer):
    friend_id = ForgivingOptionalIntField(required=False, default=None)


class MessageTTSInput(serializers.Serializer):
    message_id = NormalizedMessageIdField(required=False, default=None)
    text = serializers.CharField(required=False, allow_blank=True, allow_null=True, default='')
    voice_id = serializers.CharField(required=False, allow_blank=True, allow_null=True, default='')
    gender = serializers.CharField(required=False, allow_blank=True, allow_null=True, default='female')
    style = serializers.CharField(required=False, allow_blank=True, allow_null=True, default='', trim_whitespace=True)
    pace = serializers.CharField(required=False, allow_blank=True, allow_null=True, default='', trim_whitespace=True)
    accent = serializers.CharField(required=False, allow_blank=True, allow_null=True, default='', trim_whitespace=True)

    def validate(self, attrs):
        if not attrs.get('message_id') and not (attrs.get('text') and attrs.get('voice_id')):
            raise serializers.ValidationError('text and voice_id are required for audition')
        return attrs


# -- Responses -----------------------------------------------------------------

def friend_list_item_to_dict(friend) -> dict:
    return {
        'friend_id': friend.id,
        'last_chat_time': friend.last_chat_time,
        'message_count': friend.message_count,
        'create_time': friend.create_time,
        'character': friend.character.to_card_dict(),
        # 删除这个聊天后能否重新开始：私密角色只有作者本人能重新添加（与 get_or_create 的规则一致）
        'can_restart': friend.character.is_public or friend.character.author_id == friend.me_id,
    }


def friend_created_to_dict(friend, character) -> dict:
    return {
        'friend_id': friend.id,
        'message_count': friend.message_count,
        'character': character.to_card_dict(),
    }


def message_history_item_to_dict(message) -> dict:
    return {
        'id': message.id,
        'user_message': message.user_message,
        'output': resolve_image_url(message.output) if message.message_type == 'image' else message.output,
        'message_type': message.message_type,
        'audio_url': default_storage.url(message.audio_file) if message.audio_file else '',
        'create_time': message.create_time.isoformat(),
        'replies': [
            {
                'id': r.id,
                'output': resolve_image_url(r.output) if r.message_type == 'image' else r.output,
                'message_type': r.message_type,
                'create_time': r.create_time.isoformat(),
            }
            # pyrefly: ignore [missing-attribute]
            for r in message.replies.all()
        ],
    }


def image_message_to_dict(image_msg) -> dict:
    return {
        'id': image_msg.id,
        'user_message': image_msg.user_message,
        'output': resolve_image_url(image_msg.output),
        'message_type': image_msg.message_type,
        'create_time': image_msg.create_time.isoformat(),
    }
