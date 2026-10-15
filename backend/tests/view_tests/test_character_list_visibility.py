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


def _fetch_names(viewer, author):
    request = RequestFactory().get('/api/create/character/get_list/', {'user_id': author.id})
    if viewer:
        force_authenticate(request, user=viewer)
    response = CharacterGetListView.as_view()(request)
    assert response.status_code == 200, response.data
    return {c['name'] for c in response.data['data']}


def test_character_list_visibility():
    """
    测试 CharacterGetListView 的角色可见性：
    - 作者本人可以看到自己的公开和未公开角色。
    - 其他登录用户和匿名访客只能看到公开角色。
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
            ('匿名访客', None, {'tmp_public'}),
        ]
        for label, viewer, expected in cases:
            names = _fetch_names(viewer, author)
            assert names == expected, f"{label}: expected {expected}, got {names}"
            print(f"✅ {label}: {sorted(names)}")

        transaction.set_rollback(True)

    print("=== All visibility checks passed ===")


if __name__ == '__main__':
    test_character_list_visibility()
