import base64
import logging
from django.db import transaction
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.utils.backgrounds import (
    PRESETS, VEIL_MIN, VEIL_MAX, DESCRIPTION_MAX, STYLES, IMAGE_SIDE, QUALITIES, background_prompt,
)
from web.utils.gemini_key import GeminiKeyError, get_user_gemini_key, classify_gemini_error, gemini_client
from web.utils.image_models import background_image_request
from web.utils.throttling import RealIPScopedRateThrottle
from web.utils.uploads import InvalidUpload, cleaned_upload
from web.views.utils.photo import remove_old_photo

logger = logging.getLogger('django')


def _bad_request(msg: str) -> Response:
    return Response({'result': False, 'msg': msg}, status=400)


class BackgroundView(APIView):
    """The user's page background: GET reads it, POST changes the preset, the veil or the image, DELETE drops the image."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({'result': True, 'data': request.user.userprofile.background_dict()})

    def post(self, request):
        try:
            profile = request.user.userprofile
            image = cleaned_upload(request, 'image', 'Background image', IMAGE_SIDE)

            if 'preset' in request.data:
                preset = str(request.data.get('preset', '')).strip()
                if preset not in PRESETS:
                    return _bad_request('Unknown background.')
                if preset == 'custom' and not (image or profile.background_image):
                    return _bad_request('Upload or generate a background image first.')
                profile.background_preset = preset

            if 'veil' in request.data:
                veil = request.data.get('veil')
                if veil in (None, ''):
                    profile.background_veil = None  # back to the preset's own veil
                else:
                    try:
                        veil = int(veil)
                    except (TypeError, ValueError):
                        return _bad_request('Veil must be a number.')
                    if not VEIL_MIN <= veil <= VEIL_MAX:
                        return _bad_request(f'Veil must be between {VEIL_MIN} and {VEIL_MAX}.')
                    profile.background_veil = veil

            old_image = None
            if image:
                old_image = profile.background_image
                profile.background_image = image
                profile.background_preset = 'custom'  # a new image is shown right away

            profile.save()
            if old_image:
                # Delete the replaced file only once the new one is saved
                transaction.on_commit(lambda: remove_old_photo(old_image))
            return Response({'result': True, 'data': profile.background_dict()})

        except InvalidUpload as e:
            return _bad_request(e.msg)
        except Exception as e:
            logger.error("Update background exception: %s", e, exc_info=True)
            return Response({'result': False, 'msg': 'Failed to save the background. Please try again later.'}, status=500)

    def delete(self, request):
        profile = request.user.userprofile
        old_image = profile.background_image
        profile.background_image = None
        if profile.background_preset == 'custom':
            profile.background_preset = 'street'
        profile.save()
        if old_image:
            transaction.on_commit(lambda: remove_old_photo(old_image))
        return Response({'result': True, 'data': profile.background_dict()})


class BackgroundGenerateView(APIView):
    """Draws a background with the user's own key and returns it for preview; saving it goes through BackgroundView."""
    permission_classes = [IsAuthenticated]
    throttle_classes = [RealIPScopedRateThrottle]
    throttle_scope = 'image_generate'

    def post(self, request):
        style = str(request.data.get('style', '')).strip()
        description = str(request.data.get('description', '')).strip()
        quality = str(request.data.get('quality', 'fast')).strip()
        if style not in STYLES:
            return _bad_request('Pick a style first.')
        if quality not in QUALITIES:
            return _bad_request('Pick Fast or HD.')
        if len(description) > DESCRIPTION_MAX:
            return _bad_request(f'Keep the description under {DESCRIPTION_MAX} characters.')
        if style == 'any' and not description:
            return _bad_request('Describe what to draw, or pick a style.')

        try:
            api_key = get_user_gemini_key(request.user)
        except GeminiKeyError as e:
            return e.to_response()

        try:
            # Keep the client in a variable: google-genai closes its connection once the client object is
            # garbage-collected, so gemini_client(key).models.generate_content(...) fails before sending anything
            client = gemini_client(api_key)
            model, config = background_image_request(hd=quality == 'hd')
            response = client.models.generate_content(
                model=model, contents=background_prompt(style, description), config=config,
            )
            for candidate in getattr(response, 'candidates', []) or []:
                for part in getattr(candidate.content, 'parts', []) or []:
                    if part.inline_data and part.inline_data.data:
                        encoded = base64.b64encode(part.inline_data.data).decode('utf-8')
                        # Gemini sends JPEG; label it with whatever type it says
                        mime = getattr(part.inline_data, 'mime_type', None) or 'image/jpeg'
                        return Response({'result': True, 'image_base64': f'data:{mime};base64,{encoded}'})

            logger.warning("Background generation returned no image (style=%s, quality=%s)", style, quality)
            return Response({
                'result': False,
                'msg': "Gemini didn't draw this one. Try different words or another style.",
            }, status=502)

        except Exception as e:
            key_error = classify_gemini_error(e)
            if key_error:
                return key_error.to_response()
            logger.error("Background generation failed: %s", e, exc_info=True)
            return Response({'result': False, 'msg': "Couldn't generate the background. Please try again."}, status=500)
