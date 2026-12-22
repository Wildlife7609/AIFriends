from django.urls import path, re_path
from web.views.index import index

# ── 1. User & Account Views ──────────────────────────────────────────
from web.views.user.account.login import LoginView
from web.views.user.account.register import RegisterView
from web.views.user.account.logout import LogoutView
from web.views.user.account.refresh_token import RefreshTokenView
from web.views.user.account.get_user_info import GetUserInfoView
from web.views.user.account.change_password import ChangePasswordView
from web.views.user.account.delete_account import DeleteAccountView
from web.views.user.profile.update import UpdateProfileView
from web.views.user.gemini_key import GeminiKeyView
from web.views.user.background import BackgroundView, BackgroundGenerateView
from web.views.user.account.google import GoogleConfigView, GoogleConnectInitView

# ── 2. Character CRUD Views ──────────────────────────────────────────
from web.views.create.character.create import CharacterCreateView
from web.views.create.character.update import CharacterUpdateView
from web.views.create.character.get_single import CharacterGetSingleView
from web.views.create.character.get_list import CharacterGetListView
from web.views.create.character.remove import CharacterRemoveView
from web.views.create.character.preview_image import CharacterPreviewImageView

# ── 3. Homepage View ─────────────────────────────────────────────────
from web.views.homepage.index import HomepageIndexView

# ── 4. Friend & Message Views ────────────────────────────────────────
from web.views.friend.get_list import FriendGetListView
from web.views.friend.get_or_create import FriendGetOrCreateView
from web.views.friend.remove import FriendRemoveView
from web.views.friend.chat import FriendChatView
from web.views.friend.message.get_history import GetHistoryView
from web.views.friend.message.check_image import CheckImageView
from web.views.friend.message.asr.asr import ASRView
from web.views.friend.message.tts import MessageTTSView

urlpatterns = [
    # ── 1. User & Account ──────────────────────────────────────────
    path('api/user/account/login/', LoginView.as_view(), name='user_account_login'),
    path('api/user/account/google/config/', GoogleConfigView.as_view(), name='google_config'),
    path('api/user/account/google/connect/init/', GoogleConnectInitView.as_view(), name='google_connect_init'),
    path('api/user/account/register/', RegisterView.as_view(), name='user_account_register'),
    path('api/user/account/logout/', LogoutView.as_view(), name='user_account_logout'),
    path('api/user/account/refresh_token/', RefreshTokenView.as_view(), name='user_account_token_refresh'),
    path('api/user/account/get_user_info/', GetUserInfoView.as_view(), name='user_account_get_user_info'),
    path('api/user/account/change_password/', ChangePasswordView.as_view(), name='user_account_change_password'),
    path('api/user/account/delete/', DeleteAccountView.as_view(), name='user_account_delete'),
    path('api/user/profile/update/', UpdateProfileView.as_view(), name='user_profile_update'),
    path('api/user/gemini_key/', GeminiKeyView.as_view(), name='user_gemini_key'),
    path('api/user/background/', BackgroundView.as_view(), name='user_background'),
    path('api/user/background/generate/', BackgroundGenerateView.as_view(), name='user_background_generate'),

    # ── 2. Character CRUD ──────────────────────────────────────────
    path('api/create/character/create/', CharacterCreateView.as_view(), name='character_create'),
    path('api/create/character/update/', CharacterUpdateView.as_view(), name='character_update'),
    path('api/create/character/get_single/', CharacterGetSingleView.as_view(), name='character_get_single'),
    path('api/create/character/get_list/', CharacterGetListView.as_view(), name='character_get_list'),
    path('api/create/character/remove/', CharacterRemoveView.as_view(), name='character_remove'),
    path('api/create/character/preview_image/', CharacterPreviewImageView.as_view(), name='character_preview_image'),

    # ── 3. Homepage ────────────────────────────────────────────────
    path('api/homepage/index/', HomepageIndexView.as_view(), name='homepage_index'),

    # ── 4. Friend & Messages ───────────────────────────────────────
    path('api/friend/get_list/', FriendGetListView.as_view(), name='friend_get_list'),
    path('api/friend/get_or_create/', FriendGetOrCreateView.as_view(), name='friend_get_or_create'),
    path('api/friend/remove/', FriendRemoveView.as_view(), name='friend_remove'),
    path('api/friend/chat/', FriendChatView.as_view(), name='friend_chat'),
    path('api/friend/message/get_history/', GetHistoryView.as_view(), name='friend_message_get_history'),
    path('api/friend/message/check_image/', CheckImageView.as_view(), name='friend_message_check_image'),
    path('api/friend/message/asr/', ASRView.as_view(), name='friend_message_asr'),
    path('api/friend/message/tts/', MessageTTSView.as_view(), name='friend_message_tts'),

    # ── 5. Frontend SPA Catch-all ──────────────────────────────────
    re_path(r'^(?!media/|static/|assets/).*$', index, name='index'),
]
