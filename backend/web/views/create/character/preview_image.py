import base64
import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from google import genai
from google.genai import types as google_types
from web.utils.gemini_key import GeminiKeyError, get_user_gemini_key, classify_gemini_error

logger = logging.getLogger('django')

class CharacterPreviewImageView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            image_prompt = request.data.get('image_prompt', '').strip()
            if not image_prompt:
                return Response({
                    'result': False,
                    'msg': 'Image prompt is required for preview.'
                }, status=400)

            try:
                api_key = get_user_gemini_key(request.user)
            except GeminiKeyError as e:
                return e.to_response()

            prompt = f"{image_prompt}, smiling at the camera, portrait photo."
            logger.info("📸 [Image Preview API] Starting preview generation for prompt: '%s'", prompt)

            client = genai.Client(api_key=api_key)
            response = client.models.generate_content(
                model='gemini-3.1-flash-lite-image',
                contents=prompt,
                config=google_types.GenerateContentConfig(
                    response_modalities=["IMAGE"],
                    image_config=google_types.ImageConfig(
                        aspect_ratio="3:4"
                    )
                )
            )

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
                'msg': 'API did not return image data.'
            }, status=500)

        except Exception as e:
            key_error = classify_gemini_error(e)
            if key_error:
                return key_error.to_response()
            logger.error("❌ [Image Preview API] Preview image generation failed: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': 'Failed to generate preview image. Please check your image prompt and try again.'
            }, status=500)
