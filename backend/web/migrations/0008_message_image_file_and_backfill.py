from django.conf import settings
from django.db import migrations, models


def _normalize_image_path(raw: str) -> str:
    """Normalize legacy Message.output values (signed GCS URLs, /media/ paths, or relative paths) into storage keys."""
    if not raw:
        return ''
    if 'selfies/' in raw:
        filename = raw.split('selfies/', 1)[1].split('?')[0].split('#')[0]
        return f'selfies/{filename}'
    media_url = getattr(settings, 'MEDIA_URL', '/media/') or '/media/'
    cleaned = raw.split('?')[0].split('#')[0]
    if cleaned.startswith(media_url):
        return cleaned[len(media_url):]
    if cleaned.startswith('/media/'):
        return cleaned[len('/media/'):]
    return cleaned


BATCH_SIZE = 500


def migrate_forward(apps, schema_editor):
    Character = apps.get_model('web', 'Character')
    CharacterDetail = apps.get_model('web', 'CharacterDetail')
    Message = apps.get_model('web', 'Message')

    # 1. Backfill CharacterDetail for any legacy Character missing a 1:1 detail row
    missing_char_ids = list(
        Character.objects.filter(detail__isnull=True).values_list('id', flat=True)
    )
    if missing_char_ids:
        CharacterDetail.objects.bulk_create(
            [CharacterDetail(character_id=cid) for cid in missing_char_ids],
            batch_size=BATCH_SIZE,
            ignore_conflicts=True,
        )

    # 2. Move image storage paths from Message.output to Message.image_file in bounded chunks
    to_update = []
    qs = Message.objects.filter(message_type='image').exclude(output='').only('id', 'output', 'image_file')
    for msg in qs.iterator(chunk_size=BATCH_SIZE):
        if not msg.image_file:
            msg.image_file = _normalize_image_path(msg.output)
        msg.output = ''
        to_update.append(msg)
        if len(to_update) >= BATCH_SIZE:
            Message.objects.bulk_update(to_update, ['image_file', 'output'], batch_size=BATCH_SIZE)
            to_update.clear()
    if to_update:
        Message.objects.bulk_update(to_update, ['image_file', 'output'], batch_size=BATCH_SIZE)


def migrate_backward(apps, schema_editor):
    Message = apps.get_model('web', 'Message')
    to_update = []
    qs = Message.objects.filter(message_type='image').exclude(image_file='').only('id', 'output', 'image_file')
    for msg in qs.iterator(chunk_size=BATCH_SIZE):
        if not msg.output:
            msg.output = msg.image_file
        to_update.append(msg)
        if len(to_update) >= BATCH_SIZE:
            Message.objects.bulk_update(to_update, ['output'], batch_size=BATCH_SIZE)
            to_update.clear()
    if to_update:
        Message.objects.bulk_update(to_update, ['output'], batch_size=BATCH_SIZE)


class Migration(migrations.Migration):

    dependencies = [
        ('web', '0007_message_status'),
    ]

    operations = [
        migrations.AddField(
            model_name='message',
            name='image_file',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.AlterField(
            model_name='message',
            name='output',
            field=models.TextField(blank=True, default='', max_length=5000),
        ),
        migrations.RunPython(migrate_forward, migrate_backward),
    ]
