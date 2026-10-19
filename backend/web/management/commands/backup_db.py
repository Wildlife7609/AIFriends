"""
Back up the SQLite database to a private GCS bucket (DB_BACKUP_BUCKET).

    python manage.py backup_db                   # upload to gs://$DB_BACKUP_BUCKET/db/
    python manage.py backup_db --local-dir /tmp  # only write a local copy (for manual backups and tests)

The database runs in WAL mode, so the file is never copied directly: SQLite's
backup API makes a consistent copy while the site keeps running. The copy is
checked with PRAGMA integrity_check, gzipped, and uploaded. The server's
service account only needs permission to create objects in that bucket; old
backups are removed by the bucket's lifecycle rule, not by this command.
"""
import gzip
import os
import shutil
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


def make_backup(db_path: Path, out_dir: Path) -> Path:
    """Copy the database with SQLite's backup API, check it and gzip it. Returns the .gz path."""
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
    copy_path = out_dir / f'db-{stamp}.sqlite3'
    source = sqlite3.connect(db_path)
    target = sqlite3.connect(copy_path)
    try:
        source.backup(target)
        result = target.execute('PRAGMA integrity_check').fetchone()[0]
    finally:
        target.close()
        source.close()
    if result != 'ok':
        copy_path.unlink(missing_ok=True)
        raise CommandError(f'Backup copy failed the integrity check: {result}')

    gz_path = copy_path.with_name(copy_path.name + '.gz')
    with open(copy_path, 'rb') as src, gzip.open(gz_path, 'wb') as dst:
        shutil.copyfileobj(src, dst)
    copy_path.unlink()
    return gz_path


def upload_backup(gz_path: Path, bucket_name: str) -> str:
    from google.cloud import storage  # 只在真正上传时需要

    object_name = f'db/{gz_path.name}'
    blob = storage.Client().bucket(bucket_name).blob(object_name)
    # if_generation_match=0：只新建、不覆盖，服务器账号只有"创建对象"权限也能上传
    blob.upload_from_filename(str(gz_path), content_type='application/gzip', if_generation_match=0)
    return f'gs://{bucket_name}/{object_name}'


class Command(BaseCommand):
    help = 'Back up the SQLite database to the private GCS bucket in DB_BACKUP_BUCKET.'

    def add_arguments(self, parser):
        parser.add_argument('--local-dir', help='Write the backup to this folder instead of uploading it.')

    def handle(self, *args, **options):
        db_path = Path(settings.DATABASES['default']['NAME'])
        if not db_path.exists():
            raise CommandError(f'Database not found: {db_path}')

        if options['local_dir']:
            out_dir = Path(options['local_dir'])
            out_dir.mkdir(parents=True, exist_ok=True)
            gz_path = make_backup(db_path, out_dir)
            self.stdout.write(f'Backup written: {gz_path} ({gz_path.stat().st_size} bytes)')
            return

        bucket = os.getenv('DB_BACKUP_BUCKET', '').strip()
        if not bucket:
            raise CommandError('Set DB_BACKUP_BUCKET in .env to the private backup bucket name.')
        with tempfile.TemporaryDirectory() as tmp:
            gz_path = make_backup(db_path, Path(tmp))
            size = gz_path.stat().st_size
            location = upload_backup(gz_path, bucket)
        self.stdout.write(f'Backup uploaded: {location} ({size} bytes)')
