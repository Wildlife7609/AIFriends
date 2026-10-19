import os
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from django.contrib.auth.models import User
from django.core.cache import caches
from django.db import transaction

from web.models.character import Character
from web.models.friend import Friend, Message
from web.models.user import UserGeminiKey
from web.utils.gemini_key import save_user_gemini_key
from web.views.user.account.delete_account import DeleteAccountView
from tests.helpers import FAKE_KEY, call_view


def test_delete_account():
    """
    删除账号：先告诉用户会删掉什么；密码错误或管理员账号不能删；
    删除后账号、Key、自己的角色以及别人和这些角色的聊天都被删除，别人的账号不受影响。
    """
    print("=== Testing Delete Account ===")
    caches['throttle'].clear()
    with transaction.atomic():
        author = User.objects.create_user(username='tmp_delete_author', password='right-password')
        other = User.objects.create_user(username='tmp_delete_other', password='x')
        save_user_gemini_key(author, FAKE_KEY)
        character = Character.objects.create(author=author.userprofile, name='tmp_char', is_public=True)
        own_chat = Friend.objects.create(me=author.userprofile, character=character)
        others_chat = Friend.objects.create(me=other.userprofile, character=character)
        Message.objects.create(friend=others_chat, user_message='hi', output='hello')

        summary = call_view(DeleteAccountView, 'get', author).data['data']
        assert summary == {'characters': 1, 'others_chats': 1}, summary
        print(f"✅ 删除前说明: {summary}")

        response = call_view(DeleteAccountView, 'post', author, {'password': 'wrong'})
        assert response.status_code == 400 and User.objects.filter(id=author.id).exists()
        print("✅ 密码错误: 400，账号还在")

        response = call_view(DeleteAccountView, 'post', author, {'password': 'right-password'})
        assert response.status_code == 200 and response.cookies['refresh_token'].value == ''
        assert not User.objects.filter(id=author.id).exists()
        assert not UserGeminiKey.objects.filter(user_id=author.id).exists()
        assert not Character.objects.filter(id=character.id).exists()
        assert not Friend.objects.filter(id__in=[own_chat.id, others_chat.id]).exists()
        assert User.objects.filter(id=other.id).exists()
        print("✅ 删除成功: 账号、Key、角色、别人和这个角色的聊天都已删除；别人的账号还在；登录 cookie 已清除")

        admin = User.objects.create_superuser(username='tmp_delete_admin', password='admin-password')
        response = call_view(DeleteAccountView, 'post', admin, {'password': 'admin-password'})
        assert response.status_code == 400 and User.objects.filter(id=admin.id).exists()
        print("✅ 管理员账号: 不能在网页上删除")
        transaction.set_rollback(True)


if __name__ == '__main__':
    test_delete_account()
