from django.contrib.auth.models import User
from django.test import TestCase
from django.core.cache import caches
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from allauth.socialaccount.models import SocialAccount
from web.models.character import Character
from web.models.friend import Friend, Message


class AccountDeletionCascadeTests(TestCase):
    def setUp(self):
        caches['throttle'].clear()

    def test_unauthenticated_deletion_is_rejected(self):
        self.assertEqual(APIClient().post('/api/user/account/delete/', {'username_confirmation': 'anything'}, format='json').status_code, 401)

    def test_google_only_deletion_checks_identity_and_removes_related_data(self):
        user = User.objects.create_user(username='google_fixture')
        user.set_unusable_password()
        user.save()
        other = User.objects.create_user(username='other_user', password='password')
        character = Character.objects.create(author=user.userprofile, name='Fixture')
        chat = Friend.objects.create(me=other.userprofile, character=character, memory='memory')
        message = Message.objects.create(friend=chat, output='hello')
        SocialAccount.objects.create(user=user, provider='google', uid='google-fixture')
        token = RefreshToken.for_user(user)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION='Bearer ' + str(token.access_token))
        url = '/api/user/account/delete/'
        self.assertEqual(client.post(url, {'username_confirmation': 'wrong'}, format='json').status_code, 400)
        self.assertEqual(client.post(url, {'username_confirmation': ' google_fixture '}, format='json').status_code, 200)
        self.assertFalse(SocialAccount.objects.filter(uid='google-fixture').exists())
        self.assertFalse(Friend.objects.filter(pk=chat.pk).exists())
        self.assertFalse(Message.objects.filter(pk=message.pk).exists())
        self.assertTrue(User.objects.filter(username='other_user').exists())
        self.assertEqual(client.get('/api/user/account/get_user_info/').status_code, 401)
        client.credentials()
        client.cookies['refresh_token'] = str(token)
        self.assertEqual(client.post('/api/user/account/refresh_token/').status_code, 401)

    def test_unusable_password_without_google_link_cannot_delete(self):
        user = User.objects.create_user(username='not_google')
        user.set_unusable_password()
        user.save()
        client = APIClient()
        client.force_authenticate(user=user)
        self.assertEqual(client.post('/api/user/account/delete/', {'username_confirmation': user.username}, format='json').status_code, 400)
        self.assertTrue(User.objects.filter(username='not_google').exists())

    def test_deleting_creator_removes_others_chats_but_not_unrelated_data(self):
        author = User.objects.create_user(username='creator', password='correct-password')
        other = User.objects.create_user(username='other', password='other-password')
        character = Character.objects.create(author=author.userprofile, name='Creator character')
        other_character = Character.objects.create(author=other.userprofile, name='Other character')
        affected_chat = Friend.objects.create(
            me=other.userprofile, character=character, memory='A private memory',
        )
        unaffected_chat = Friend.objects.create(
            me=other.userprofile, character=other_character, memory='A different memory',
        )
        affected_message = Message.objects.create(friend=affected_chat, output='Affected')
        unaffected_message = Message.objects.create(friend=unaffected_chat, output='Unaffected')
        SocialAccount.objects.create(user=author, provider='google', uid='test-subject')
        author_id = author.pk

        client = APIClient()
        client.force_authenticate(user=author)
        summary = client.get('/api/user/account/delete/')
        self.assertEqual(summary.data['data'], {'characters': 1, 'others_chats': 1})
        self.assertEqual(client.post('/api/user/account/delete/', {'username_confirmation': 'creator'}, format='json').status_code, 400)
        response = client.post('/api/user/account/delete/', {'password': 'correct-password'}, format='json')

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(pk=author_id).exists())
        self.assertFalse(Character.objects.filter(pk=character.pk).exists())
        self.assertFalse(Friend.objects.filter(pk=affected_chat.pk).exists())
        self.assertFalse(Message.objects.filter(pk=affected_message.pk).exists())
        self.assertFalse(SocialAccount.objects.filter(provider='google', uid='test-subject').exists())
        self.assertTrue(User.objects.filter(pk=other.pk).exists())
        self.assertTrue(Character.objects.filter(pk=other_character.pk).exists())
        self.assertTrue(Friend.objects.filter(pk=unaffected_chat.pk, memory='A different memory').exists())
        self.assertTrue(Message.objects.filter(pk=unaffected_message.pk).exists())
