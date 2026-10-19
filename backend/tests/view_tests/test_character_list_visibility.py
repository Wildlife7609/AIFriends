import os
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

from django.contrib.auth.models import User
from django.db import transaction
from django.test import RequestFactory
from rest_framework.test import force_authenticate
from web.models.character import Character
from web.views.create.character.get_list import CharacterGetListView
from web.views.friend.get_or_create import FriendGetOrCreateView
from web.views.friend.get_list import FriendGetListView
from tests.helpers import call_view


def _request_list(viewer, author):
    request = RequestFactory().get('/api/create/character/get_list/', {'user_id': author.id})
    if viewer:
        force_authenticate(request, user=viewer)
    return CharacterGetListView.as_view()(request)


def _fetch_names(viewer, author):
    response = _request_list(viewer, author)
    assert response.status_code == 200, response.data
    return {c['name'] for c in response.data['data']}


def test_character_list_visibility():
    """
    测试 CharacterGetListView 的角色可见性：
    - 作者本人可以看到自己的公开和未公开角色。
    - 其他登录用户只能看到公开角色。
    - 匿名访客需要先登录（401），拿不到任何数据。
    所有测试数据都在事务中创建，结束后回滚，不影响本地数据库。
    """
    print("=== Testing Character List Visibility ===")

    with transaction.atomic():
        author = User.objects.create_user(username='tmp_visibility_author', password='x')
        other = User.objects.create_user(username='tmp_visibility_other', password='x')
        Character.objects.create(author=author.userprofile, name='tmp_public', is_public=True)
        Character.objects.create(author=author.userprofile, name='tmp_private', is_public=False)

        cases = [
            ('作者本人', author, {'tmp_public', 'tmp_private'}),
            ('其他用户', other, {'tmp_public'}),
        ]
        for label, viewer, expected in cases:
            names = _fetch_names(viewer, author)
            assert names == expected, f"{label}: expected {expected}, got {names}"
            print(f"✅ {label}: {sorted(names)}")

        response = _request_list(None, author)
        assert response.status_code == 401, f"匿名访客: expected 401, got {response.status_code}"
        assert 'data' not in response.data, "匿名访客不应拿到任何角色数据"
        print("✅ 匿名访客: 401，没有返回任何角色")

        transaction.set_rollback(True)

    print("=== All visibility checks passed ===")


def _add_friend(user, character):
    request = RequestFactory().post('/api/friend/get_or_create/', {'character_id': character.id})
    force_authenticate(request, user=user)
    return FriendGetOrCreateView.as_view()(request)


def test_private_character_friendship():
    """
    测试 FriendGetOrCreateView 对未公开角色的限制：
    - 其他用户不能添加别人的未公开角色（返回 404，和角色不存在一样）。
    - 作者本人可以添加自己的未公开角色。
    - 公开角色任何登录用户都可以添加。
    - 角色公开时已建立的好友关系，在角色改为未公开后仍然可以访问。
    所有测试数据都在事务中创建，结束后回滚，不影响本地数据库。
    """
    print("=== Testing Private Character Friendship ===")

    with transaction.atomic():
        author = User.objects.create_user(username='tmp_friend_author', password='x')
        other = User.objects.create_user(username='tmp_friend_other', password='x')
        public = Character.objects.create(author=author.userprofile, name='tmp_public', is_public=True)
        private = Character.objects.create(author=author.userprofile, name='tmp_private', is_public=False)

        assert _add_friend(other, private).status_code == 404
        print("✅ 其他用户添加未公开角色: 404")

        assert _add_friend(author, private).status_code == 200
        print("✅ 作者添加自己的未公开角色: 200")

        response = _add_friend(other, public)
        assert response.status_code == 200 and response.data['created'] is True
        print("✅ 其他用户添加公开角色: 200")

        public.is_public = False
        public.save(update_fields=['is_public'])
        response = _add_friend(other, public)
        assert response.status_code == 200 and response.data['created'] is False
        print("✅ 角色改为未公开后，已有好友关系仍可访问: 200")

        # 好友列表告诉前端：删除这个聊天后能否重新开始（删除确认框据此提醒用户）
        def can_restart(user):
            data = call_view(FriendGetListView, 'get', user).data['data']
            return {f['character']['name']: f['can_restart'] for f in data}
        assert can_restart(other) == {'tmp_public': False}
        assert can_restart(author) == {'tmp_private': True}
        print("✅ 好友列表: 别人的私密角色 can_restart=False，作者自己的 can_restart=True")

        transaction.set_rollback(True)

    print("=== All friendship checks passed ===")


if __name__ == '__main__':
    test_character_list_visibility()
    test_private_character_friendship()
