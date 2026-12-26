"""
Account, profile, Gemini key, and background domain service.

Pure business logic — never touches DRF `Request` or `Response` objects.
"""
import base64
import logging

from allauth.socialaccount.models import SocialAccount
from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.db import transaction
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken

from web.models.character import Character
from web.models.friend import Friend
from web.models.user import UserGeminiKey
from web.tasks import delete_storage_files
from web.utils.backgrounds import IMAGE_SIDE, background_prompt
from web.utils.errors import AppError, BadRequestError, ConflictError, ErrorCode
from web.utils.gemini_key import (
    delete_user_gemini_key,
    gemini_client,
    get_user_gemini_key,
    save_user_gemini_key,
    translate_gemini_errors,
    validate_gemini_key,
)
from web.utils.image_models import background_image_request
from web.utils.storage import remove_old_photo
from web.utils.uploads import AVATAR_SIDE, clean_image

logger = logging.getLogger('django')


class BackgroundGenerationError(AppError):
    status_code = 502
    default_code = ErrorCode.SERVICE_UNAVAILABLE


# -- Auth & Account ------------------------------------------------------------

def login_user(username: str, password: str) -> tuple[User, RefreshToken]:
    user = authenticate(username=username, password=password)
    if not user:
        raise BadRequestError('Invalid username or password.')
    return user, RefreshToken.for_user(user)


def register_user(username: str, password: str) -> tuple[User, RefreshToken]:
    if not settings.ALLOW_REGISTRATION:
        raise BadRequestError('Registration is currently unavailable.')

    if User.objects.filter(username=username).exists():
        raise BadRequestError(
            'Username already exists.',
            details={'username': ['Username already exists.']},
        )

    user = User.objects.create_user(username=username, password=password)
    return user, RefreshToken.for_user(user)


def revoke_refresh_token(user, refresh_token: str | None) -> None:
    """Revoke the refresh token itself if present; reject if it belongs to another account."""
    if not refresh_token:
        return
    try:
        token = RefreshToken(refresh_token)
    except TokenError:
        return  # invalid, expired, or already revoked

    token_user_id = token.get(api_settings.USER_ID_CLAIM)
    current_user_id = getattr(user, api_settings.USER_ID_FIELD)
    if token_user_id is None or str(token_user_id) != str(current_user_id):
        raise ConflictError(
            'Active browser session belongs to another account.',
            ErrorCode.SESSION_MISMATCH,
        )
    token.blacklist()


def rotate_refresh_token(refresh_token: str) -> RefreshToken | None:
    """
    Validate and rotate a refresh token.
    Returns the new RefreshToken, or None if invalid/expired/revoked/user inactive.
    """
    try:
        old = RefreshToken(refresh_token)
    except TokenError:
        return None

    user = User.objects.filter(pk=old.get(api_settings.USER_ID_CLAIM), is_active=True).first()
    if user is None:
        return None

    new = RefreshToken.for_user(user)
    old.blacklist()
    return new


def change_password(user: User, old_password: str, new_password: str) -> None:
    if not user.check_password(old_password):
        raise BadRequestError(
            'The original password is incorrect.',
            details={'old_password': ['The original password is incorrect.']},
        )
    user.set_password(new_password)
    user.save()


def get_delete_account_summary(user: User) -> tuple[int, int]:
    characters = Character.objects.filter(author__user=user)
    others_chats = Friend.objects.filter(character__in=characters).exclude(me__user=user)
    return characters.count(), others_chats.count()


def delete_account(user: User, *, password: str = '', username_confirmation: str = '') -> None:
    if user.is_superuser:
        # 管理员账号只能在服务器上处理，避免误删
        raise BadRequestError("Admin accounts can't be deleted here.")

    if user.has_usable_password():
        if not user.check_password(password or ''):
            raise BadRequestError('Incorrect password.')
    else:
        if not SocialAccount.objects.filter(user=user, provider='google').exists():
            raise BadRequestError('Account deletion is unavailable.')
        if (username_confirmation or '').strip() != user.username:
            raise BadRequestError('Username confirmation does not match.')

    user_id = user.id
    with transaction.atomic():
        user.delete()
    logger.info("Account deleted: user=%s", user_id)


# -- Profile -------------------------------------------------------------------

def update_profile(user: User, data: dict):
    user_profile = user.userprofile
    username = data['username']
    profile = data['profile'][:500]
    raw_photo = data.get('photo')
    # 只接受真正的图片，重新保存为 JPEG/PNG（见 web/utils/uploads.py）
    photo = clean_image(raw_photo, 'Profile photo', AVATAR_SIDE, field='photo') if raw_photo else None

    if username != user.username and User.objects.filter(username=username).exists():
        raise BadRequestError("Username already exists", details={'username': ['Username already exists']})

    old_photo = None
    if photo:
        old_photo = user_profile.photo
        user_profile.photo = photo

    user.username = username
    user_profile.profile = profile

    # 引入 Django 的 transaction 原子锁（save 会自动更新 update_time）
    with transaction.atomic():
        user_profile.save()
        user.save()

    # 全部安全落袋后，再动手删旧的！
    if old_photo:
        remove_old_photo(old_photo)

    return user_profile


# -- Gemini API Key ------------------------------------------------------------

def get_gemini_key_record(user: User) -> UserGeminiKey | None:
    return UserGeminiKey.objects.filter(user=user).first()


def save_gemini_key(user: User, api_key: str) -> UserGeminiKey:
    key = (api_key or '').strip()
    if not key or len(key) < 20 or len(key) > 200 or any(c.isspace() for c in key):
        raise BadRequestError(
            "That doesn't look like a Gemini API key. Copy it again from Google AI Studio.",
            ErrorCode.GEMINI_KEY_INVALID,
        )
    validate_gemini_key(key)
    return save_user_gemini_key(user, key)


def remove_gemini_key(user: User) -> None:
    delete_user_gemini_key(user)


# -- Page Background -----------------------------------------------------------

def update_background(user: User, data: dict) -> dict:
    profile = user.userprofile
    raw_image = data.get('image')
    image = clean_image(raw_image, 'Background image', IMAGE_SIDE, field='image') if raw_image else None

    if 'preset' in data:
        preset = data['preset']
        if preset == 'custom' and not (image or profile.background_image):
            raise BadRequestError('Upload or generate a background image first.')
        profile.background_preset = preset

    if 'veil' in data:
        profile.background_veil = data['veil']

    old_image_name = None
    if image:
        if profile.background_image:
            old_image_name = profile.background_image.name
        profile.background_image = image
        profile.background_preset = 'custom'  # a new image is shown right away

    with transaction.atomic():
        profile.save()
        if old_image_name:
            delete_storage_files.enqueue([old_image_name])
    return profile.background_dict()


def delete_background(user: User) -> dict:
    profile = user.userprofile
    old_image_name = profile.background_image.name if profile.background_image else None
    profile.background_image = None
    if profile.background_preset == 'custom':
        profile.background_preset = 'street'
    with transaction.atomic():
        profile.save()
        if old_image_name:
            delete_storage_files.enqueue([old_image_name])
    return profile.background_dict()


def generate_background(user: User, *, style: str, description: str = '', quality: str = 'fast') -> str:
    api_key = get_user_gemini_key(user)

    with translate_gemini_errors():
        # Keep the client in a variable: google-genai closes its connection once the client object is
        # garbage-collected, so gemini_client(key).models.generate_content(...) fails before sending anything
        client = gemini_client(api_key)
        model, config = background_image_request(hd=quality == 'hd')
        response = client.models.generate_content(
            model=model,
            contents=background_prompt(style, description),
            config=config,
        )

    for candidate in getattr(response, 'candidates', []) or []:
        for part in getattr(candidate.content, 'parts', []) or []:
            if part.inline_data and part.inline_data.data:
                encoded = base64.b64encode(part.inline_data.data).decode('utf-8')
                # Gemini sends JPEG; label it with whatever type it says
                mime = getattr(part.inline_data, 'mime_type', None) or 'image/jpeg'
                return f'data:{mime};base64,{encoded}'

    logger.warning("Background generation returned no image (style=%s, quality=%s)", style, quality)
    raise BackgroundGenerationError("Gemini didn't draw this one. Try different words or another style.")
