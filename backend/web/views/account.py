"""Account, profile, Gemini key, and background HTTP views (thin routes)."""
import logging

from django.conf import settings
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from web.serializers.account import (
    BackgroundGenerateInput,
    BackgroundUpdateInput,
    ChangePasswordInput,
    DeleteAccountInput,
    GeminiKeyInput,
    LoginInput,
    ProfileUpdateInput,
    RegisterInput,
    SetPasswordInput,
    delete_account_summary_to_dict,
    gemini_key_status_to_dict,
)
from web.serializers.common import parse_input
from web.services import account_service
from web.services.auth_methods import build_user_auth_payload, set_refresh_cookie
from web.services.google_auth import (
    REAUTH_VERIFIED_MARKER,
    clear_auth_flow_session_markers,
    has_valid_reauth_set_password,
)
from web.utils.errors import BadRequestError
from web.utils.throttling import RealIPScopedRateThrottle

logger = logging.getLogger('django')


def _refresh_failed(msg='Token refresh failed. Please log in again.'):
    # Drop the cookie too, so the browser stops retrying a token that will never work again
    response = Response({'msg': msg}, status=401)
    response.delete_cookie('refresh_token')
    return response


# -- Auth & Session ------------------------------------------------------------

class LoginView(APIView):
    throttle_classes = [RealIPScopedRateThrottle]
    throttle_scope = 'login'

    def post(self, request):
        data = parse_input(LoginInput, request.data)
        user, refresh = account_service.login_user(data['username'], data['password'])
        response = Response({
            'msg': 'Login success.',
            'data': build_user_auth_payload(user, access_token=refresh.access_token),
        })
        set_refresh_cookie(response, refresh)
        return response


class RegisterView(APIView):
    throttle_classes = [RealIPScopedRateThrottle]
    throttle_scope = 'login'

    def post(self, request):
        if not settings.ALLOW_REGISTRATION:
            raise BadRequestError('Registration is currently unavailable.')
        data = parse_input(RegisterInput, request.data)
        user, refresh = account_service.register_user(data['username'], data['password'])
        response = Response({
            'msg': 'Register success.',
            'data': build_user_auth_payload(user, access_token=refresh.access_token),
        })
        set_refresh_cookie(response, refresh)
        return response


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        account_service.revoke_refresh_token(request.user, request.COOKIES.get('refresh_token'))
        clear_auth_flow_session_markers(getattr(request._request, 'session', None))
        response = Response({'msg': 'Logout success.'})
        response.delete_cookie('refresh_token')
        return response


class RefreshTokenView(APIView):
    def post(self, request):
        try:
            refresh_token = request.COOKIES.get('refresh_token')
            if not refresh_token:
                return Response({'msg': 'refresh_token is null.'}, status=401)

            new_token = account_service.rotate_refresh_token(refresh_token)
            if new_token is None:
                return _refresh_failed()

            response = Response({
                'msg': 'Refresh token success.',
                'access': str(new_token.access_token),
            })
            set_refresh_cookie(response, new_token)
            return response
        except Exception as e:
            logger.error("RefreshToken exception: %s", e, exc_info=True)
            return _refresh_failed()


class GetUserInfoView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        data = build_user_auth_payload(request.user)
        data['reauth_set_password_valid'] = has_valid_reauth_set_password(
            getattr(request._request, 'session', None),
            request.user,
        )
        return Response({
            'msg': 'Success',
            'data': data,
        })


@method_decorator(never_cache, name='dispatch')
class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [RealIPScopedRateThrottle]
    throttle_scope = 'account_security'

    def post(self, request):
        data = parse_input(ChangePasswordInput, request.data)
        new_refresh = account_service.change_password(
            request.user,
            data['old_password'],
            data['new_password'],
        )
        clear_auth_flow_session_markers(getattr(request._request, 'session', None))
        response = Response({
            'msg': 'Password changed successfully!',
            'data': {
                'access_token': str(new_refresh.access_token),
            },
        })
        set_refresh_cookie(response, new_refresh)
        return response


@method_decorator(never_cache, name='dispatch')
class SetPasswordView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [RealIPScopedRateThrottle]
    throttle_scope = 'account_security'

    def post(self, request):
        data = parse_input(SetPasswordInput, request.data)
        session = getattr(request._request, 'session', None)
        target_user, new_refresh = account_service.set_initial_password(
            request.user,
            data['new_password'],
            session.get(REAUTH_VERIFIED_MARKER) if session is not None else None,
        )
        clear_auth_flow_session_markers(session)
        payload = build_user_auth_payload(target_user, access_token=new_refresh.access_token)
        payload['reauth_set_password_valid'] = False
        response = Response({
            'msg': 'Password set successfully!',
            'data': payload,
        })
        set_refresh_cookie(response, new_refresh)
        return response


class DeleteAccountView(APIView):
    """
    GET：删除前告诉用户会删掉什么（自己的角色数，以及别人和这些角色的聊天数）。
    POST：确认密码或用户名后删除账号（级联删除与文件清理由 signals 处理）。
    """
    permission_classes = [IsAuthenticated]
    throttle_classes = [RealIPScopedRateThrottle]
    throttle_scope = 'login'

    def get(self, request):
        characters, others_chats = account_service.get_delete_account_summary(request.user)
        return Response({
            'data': delete_account_summary_to_dict(characters, others_chats),
        })

    def post(self, request):
        data = parse_input(DeleteAccountInput, request.data)
        account_service.delete_account(
            request.user,
            password=data.get('password') or '',
            username_confirmation=data.get('username_confirmation') or '',
        )
        clear_auth_flow_session_markers(getattr(request._request, 'session', None))
        response = Response({'msg': 'Your account has been deleted.'})
        response.delete_cookie('refresh_token')
        return response


# -- Profile, Gemini Key & Background -----------------------------------------

class UpdateProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        data = parse_input(ProfileUpdateInput, request.data)
        user_profile = account_service.update_profile(request.user, data)
        return Response({
            'msg': 'Profile updated successfully',
            'data': user_profile.to_dict(),
        })


class GeminiKeyView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [RealIPScopedRateThrottle]
    throttle_scope = 'gemini_key'

    def get(self, request):
        record = account_service.get_gemini_key_record(request.user)
        return Response({'data': gemini_key_status_to_dict(record)})

    def post(self, request):
        data = parse_input(GeminiKeyInput, request.data)
        record = account_service.save_gemini_key(request.user, data['api_key'])
        return Response({
            'msg': 'Gemini API key saved.',
            'data': gemini_key_status_to_dict(record),
        })

    def delete(self, request):
        account_service.remove_gemini_key(request.user)
        return Response({
            'msg': 'Gemini API key removed.',
            'data': gemini_key_status_to_dict(None),
        })


class BackgroundView(APIView):
    """The user's page background: GET reads it, POST updates preset/veil/image, DELETE drops the image."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({'data': request.user.userprofile.background_dict()})

    def post(self, request):
        data = parse_input(BackgroundUpdateInput, request.data)
        bg = account_service.update_background(request.user, data)
        return Response({'data': bg})

    def delete(self, request):
        bg = account_service.delete_background(request.user)
        return Response({'data': bg})


class BackgroundGenerateView(APIView):
    """Draws a background with the user's own key and returns it for preview; saving goes through BackgroundView."""
    permission_classes = [IsAuthenticated]
    throttle_classes = [RealIPScopedRateThrottle]
    throttle_scope = 'image_generate'

    def post(self, request):
        data = parse_input(BackgroundGenerateInput, request.data)
        image_base64 = account_service.generate_background(
            request.user,
            style=data['style'],
            description=data.get('description', ''),
            quality=data.get('quality', 'fast'),
        )
        return Response({'image_base64': image_base64})
