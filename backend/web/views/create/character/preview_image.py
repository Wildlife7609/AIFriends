import base64
import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.utils.errors import BadRequestError, ErrorCode
from web.utils.gemini_key import get_user_gemini_key, gemini_client, translate_gemini_errors
from web.utils.image_models import image_request

logger = logging.getLogger('django')


class CharacterPreviewImageView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        image_prompt = request.data.get('image_prompt', '').strip()
        if not image_prompt:
            raise BadRequestError('Image prompt is required for preview.')

        api_key = get_user_gemini_key(request.user)

        prompt = f"{image_prompt}, smiling at the camera, portrait photo."
        logger.info("📸 [Image Preview API] Starting preview generation for prompt: '%s'", prompt)

        with translate_gemini_errors():
            client = gemini_client(api_key)
            model, config = image_request()
            response = client.models.generate_content(model=model, contents=prompt, config=config)

        # Extract image bytes and return immediately
        for candidate in getattr(response, 'candidates', []) or []:
            for part in getattr(candidate.content, 'parts', []) or []:
                if part.inline_data and part.inline_data.data:
                    encoded = base64.b64encode(part.inline_data.data).decode('utf-8')
                    logger.info("✅ [Image Preview API] Successfully generated preview image.")
                    return Response({
                        'result': True,
                        'image_base64': f"data:image/jpeg;base64,{encoded}"
                    })

        logger.warning("⚠️ [Image Preview API] API did not return image data.")
        return Response({
            'result': False,
            'code': ErrorCode.INTERNAL_ERROR,
            'msg': 'API did not return image data.'
        }, status=500)
