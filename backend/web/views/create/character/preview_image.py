import os
import base64
import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from google import genai
from google.genai import types as google_types

logger = logging.getLogger('chat')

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

            api_key = os.environ.get("GEMINI_API_KEY")
            if not api_key:
                return Response({
                    'result': False,
                    'msg': 'GEMINI_API_KEY is not configured.'
                }, status=500)

            client = genai.Client(api_key=api_key)
            # Use a default test scene to demonstrate character appearance
            test_scene = "smiling at the camera, portrait photo"
            detailed_prompt = f"{image_prompt}, {test_scene}."

            logger.info("📸 [Image Preview API] Starting preview generation for prompt: '%s'", detailed_prompt)

            response = client.models.generate_content(
                model='gemini-3.1-flash-image-preview',
                contents=detailed_prompt,
                config=google_types.GenerateContentConfig(
                    response_modalities=["IMAGE"],
                    image_config=google_types.ImageConfig(
                        aspect_ratio="3:4"
                    )
                )
            )

            image_bytes = None
            if (response.candidates
                    and response.candidates[0].content
                    and response.candidates[0].content.parts):
                for part in response.candidates[0].content.parts:
                    if part.inline_data and part.inline_data.data:
                        image_bytes = part.inline_data.data
                        break

            if image_bytes:
                encoded = base64.b64encode(image_bytes).decode('utf-8')
                logger.info("✅ [Image Preview API] Successfully generated preview image.")
                return Response({
                    'result': True,
                    'image_base64': f"data:image/jpeg;base64,{encoded}"
                })
            else:
                logger.warning("⚠️ [Image Preview API] API did not return image data.")
                return Response({
                    'result': False,
                    'msg': 'API did not return image data.'
                }, status=500)

        except Exception as e:
            logger.error("❌ [Image Preview API] Preview image generation failed: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': 'Failed to generate preview image. Please check your image prompt and try again.'
            }, status=500)
