import ast
import importlib
import inspect
from io import BytesIO
from unittest.mock import patch

from PIL import Image
from django.apps import apps as django_apps
from django.contrib.auth.models import User
from django.core.files.storage import InMemoryStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, transaction
from django.test import TestCase, override_settings
from django_tasks_db.models import DBTaskResult

from web.models.character import Character, CharacterDetail, LoreStatus
from web.models.friend import Friend, Message, MessageStatus
from web.models.user import UserProfile
from web.serializers.friend import image_message_to_dict, message_history_item_to_dict
from web.services import account_service, lore_service, photo_service
from web.tasks import schedule_lore_indexing


DATABASE_TASKS = {'default': {'BACKEND': 'django_tasks_db.DatabaseBackend'}}


def _png_upload(name='bg.png') -> SimpleUploadedFile:
    buf = BytesIO()
    Image.new('RGB', (32, 32), (100, 150, 200)).save(buf, 'PNG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/png')


class DataModelAndDependencyInvariantsTests(TestCase):
    def test_character_auto_creates_detail_invariant(self):
        user = User.objects.create_user(username='inv_char_user', password='x')
        character = Character.objects.create(author=user.userprofile, name='InvariantChar')

        self.assertTrue(CharacterDetail.objects.filter(character=character).exists())
        self.assertEqual(character.detail.prompt, '')
        self.assertEqual(character.detail.lore_text, '')
        self.assertEqual(character.detail.image_prompt, '')

    def test_message_image_uses_image_file_and_keeps_output_empty(self):
        user = User.objects.create_user(username='inv_img_user', password='x')
        character = Character.objects.create(author=user.userprofile, name='ImgChar')
        friend = Friend.objects.create(me=user.userprofile, character=character)
        turn = Message.objects.create(friend=friend, user_message='photo?', output='Here!')
        photo = Message.objects.create(
            friend=friend,
            reply_to=turn,
            user_message='',
            output='',
            message_type='image',
            status=MessageStatus.GENERATING,
        )

        storage = InMemoryStorage()
        with patch('web.services.photo_service._draw', return_value=b'fake-jpeg-bytes'), \
             patch('web.services.photo_service.default_storage', storage), \
             patch('web.models.friend.default_storage', storage):
            photo_service.generate(photo.id, 'at the beach', 'fake-key')

            photo.refresh_from_db()
            self.assertEqual(photo.status, MessageStatus.DONE)
            self.assertEqual(photo.output, '')
            self.assertTrue(photo.image_file.startswith('selfies/'))
            self.assertTrue(photo.image_file.endswith('.jpg'))

            payload = image_message_to_dict(photo)
            self.assertEqual(payload['output'], storage.url(photo.image_file))

            history = message_history_item_to_dict(turn)
            self.assertEqual(history['replies'][0]['output'], storage.url(photo.image_file))

    def test_migration_0008_normalizes_legacy_image_paths(self):
        mod = importlib.import_module('web.migrations.0008_message_image_file_and_backfill')
        normalize = mod._normalize_image_path

        self.assertEqual(
            normalize('https://storage.googleapis.com/bucket/selfies/abc.jpg?X-Goog-Signature=123#frag'),
            'selfies/abc.jpg',
        )
        self.assertEqual(normalize('/media/selfies/def.jpg'), 'selfies/def.jpg')
        self.assertEqual(normalize('selfies/ghi.jpg'), 'selfies/ghi.jpg')
        self.assertEqual(normalize('/media/other/pic.png?v=1'), 'other/pic.png')
        self.assertEqual(normalize(''), '')

    def test_migration_0008_forward_and_backward_data_behavior(self):
        mod = importlib.import_module('web.migrations.0008_message_image_file_and_backfill')
        user = User.objects.create_user(username='inv_mig_user', password='x')
        character = Character.objects.create(author=user.userprofile, name='MigChar')
        # Simulate a legacy Character without CharacterDetail
        CharacterDetail.objects.filter(character=character).delete()
        self.assertFalse(CharacterDetail.objects.filter(character=character).exists())

        friend = Friend.objects.create(me=user.userprofile, character=character)
        text_msg = Message.objects.create(friend=friend, user_message='hi', output='hello world', message_type='text')
        img_msg = Message.objects.create(
            friend=friend,
            reply_to=text_msg,
            output='https://storage.googleapis.com/bucket/selfies/legacy.jpg?X-Goog-Signature=xyz',
            message_type='image',
        )

        mod.migrate_forward(django_apps, connection.schema_editor())

        self.assertTrue(CharacterDetail.objects.filter(character=character).exists())
        text_msg.refresh_from_db()
        img_msg.refresh_from_db()
        self.assertEqual(text_msg.output, 'hello world')
        self.assertEqual(text_msg.image_file, '')
        self.assertEqual(img_msg.image_file, 'selfies/legacy.jpg')
        self.assertEqual(img_msg.output, '')

        mod.migrate_backward(django_apps, connection.schema_editor())
        img_msg.refresh_from_db()
        self.assertEqual(img_msg.output, 'selfies/legacy.jpg')

    def test_lore_service_has_no_circular_import_on_tasks(self):
        tree = ast.parse(inspect.getsource(lore_service))
        imported_modules = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_modules.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.append(node.module)
        self.assertFalse(any(m == 'web.tasks' or m.startswith('web.tasks.') for m in imported_modules), imported_modules)

        user = User.objects.create_user(username='inv_lore_user', password='x')
        character = Character.objects.create(author=user.userprofile, name='LoreChar')
        with override_settings(TASKS=DATABASE_TASKS):
            schedule_lore_indexing(character.id)
            character.refresh_from_db()
            self.assertEqual(character.lore_status, LoreStatus.PENDING)
            self.assertIsNotNone(character.lore_status_at)
            self.assertTrue(
                DBTaskResult.objects.filter(
                    task_path='web.tasks.index_character_lore',
                    status='READY',
                ).exists()
            )

    def test_background_cleanup_enqueues_task_transactionally(self):
        user = User.objects.create_user(username='inv_bg_user', password='x')
        storage = InMemoryStorage()
        field = UserProfile._meta.get_field('background_image')

        with override_settings(TASKS=DATABASE_TASKS), patch.object(field, 'storage', storage):
            account_service.update_background(user, {'image': _png_upload('first.png')})
            first_name = UserProfile.objects.get(user=user).background_image.name
            self.assertEqual(
                DBTaskResult.objects.filter(task_path='web.tasks.delete_storage_files').count(),
                0,
            )

            # Replacing background inside a rolled-back transaction must also roll back the delete task
            try:
                with transaction.atomic():
                    account_service.update_background(user, {'image': _png_upload('second.png')})
                    self.assertEqual(
                        DBTaskResult.objects.filter(task_path='web.tasks.delete_storage_files').count(),
                        1,
                    )
                    raise RuntimeError('rollback')
            except RuntimeError:
                pass
            self.assertEqual(
                DBTaskResult.objects.filter(task_path='web.tasks.delete_storage_files').count(),
                0,
            )

            # Deleting background commits the delete task with the old file name
            user.userprofile.refresh_from_db()
            account_service.delete_background(user)
            tasks = list(DBTaskResult.objects.filter(task_path='web.tasks.delete_storage_files'))
            self.assertEqual(len(tasks), 1)
            self.assertEqual(tasks[0].args_kwargs, {'args': [[first_name]], 'kwargs': {}})
