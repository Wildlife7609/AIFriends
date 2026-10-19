import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.utils.throttling import RealIPScopedRateThrottle
from web.models.user import UserGeminiKey
from web.utils.gemini_key import (
    GeminiKeyError, validate_gemini_key, save_user_gemini_key, delete_user_gemini_key,
)

logger = logging.getLogger('django')


def _status(record: UserGeminiKey | None) -> dict:
    # Never include the key itself: only whether one is set and its last 4 characters
    if not record:
        return {'has_key': False, 'key_hint': '', 'update_time': None}
    return {'has_key': True, 'key_hint': record.key_hint, 'update_time': record.update_time}


class GeminiKeyView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [RealIPScopedRateThrottle]
    throttle_scope = 'gemini_key'

    def get(self, request):
        record = UserGeminiKey.objects.filter(user=request.user).first()
        return Response({'result': True, 'data': _status(record)})

    def post(self, request):
        try:
            api_key = str(request.data.get('api_key', '')).strip()
            if not api_key or len(api_key) < 20 or len(api_key) > 200 or any(c.isspace() for c in api_key):
                return Response({
                    'result': False,
                    'code': 'gemini_key_invalid',
                    'msg': "That doesn't look like a Gemini API key. Copy it again from Google AI Studio.",
                }, status=400)

            validate_gemini_key(api_key)
            record = save_user_gemini_key(request.user, api_key)
            return Response({'result': True, 'msg': 'Gemini API key saved.', 'data': _status(record)})
        except GeminiKeyError as e:
            return e.to_response()
        except Exception as e:
            logger.error("Save Gemini key exception: %s", type(e).__name__)
            return Response({'result': False, 'msg': 'Failed to save the key. Please try again later.'}, status=500)

    def delete(self, request):
        delete_user_gemini_key(request.user)
        return Response({'result': True, 'msg': 'Gemini API key removed.', 'data': _status(None)})
