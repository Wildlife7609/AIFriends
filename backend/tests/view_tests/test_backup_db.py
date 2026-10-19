import os
import django

# Initialize Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
django.setup()

import gzip
import sqlite3
import tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

from django.core.management import call_command
from django.core.management.base import CommandError

from web.management.commands.backup_db import make_backup


def _wal_database(folder: Path):
    """一个 WAL 模式的数据库，最新写入还留在 -wal 文件里（和线上运行中的情况一样）。"""
    path = folder / 'db.sqlite3'
    conn = sqlite3.connect(path)
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA wal_autocheckpoint=0')  # 不自动合并，确保数据只在 -wal 里
    conn.execute('CREATE TABLE notes (text TEXT)')
    conn.executemany('INSERT INTO notes VALUES (?)', [('first',), ('latest',)])
    conn.commit()
    return path, conn


def test_backup_includes_latest_writes():
    """备份用 SQLite 的备份接口：包含还在 -wal 文件里的最新数据，并通过完整性检查后压缩。"""
    print("=== Testing Database Backup ===")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        db_path, conn = _wal_database(tmp)
        assert (tmp / 'db.sqlite3-wal').stat().st_size > 0
        out = tmp / 'out'
        out.mkdir()
        gz_path = make_backup(db_path, out)
        conn.close()

        restored = tmp / 'restored.sqlite3'
        restored.write_bytes(gzip.decompress(gz_path.read_bytes()))
        check = sqlite3.connect(restored)
        rows = [r[0] for r in check.execute('SELECT text FROM notes')]
        integrity = check.execute('PRAGMA integrity_check').fetchone()[0]
        check.close()
        assert rows == ['first', 'latest'] and integrity == 'ok', (rows, integrity)
        assert gz_path.name.startswith('db-') and gz_path.name.endswith('.sqlite3.gz')
        assert list(out.iterdir()) == [gz_path], '只留下压缩后的文件'
        print(f"✅ 备份包含还在 WAL 里的最新数据，完整性 ok，压缩为 {gz_path.name}")


def test_backup_command_uploads_without_overwriting():
    """上传到 DB_BACKUP_BUCKET 的 db/ 目录，只新建不覆盖；没设置存储桶时报错而不是悄悄跳过。"""
    print("=== Testing Backup Upload ===")
    with tempfile.TemporaryDirectory() as tmp:
        db_path, conn = _wal_database(Path(tmp))
        conn.close()
        client = MagicMock()
        with patch.dict(os.environ, {'DB_BACKUP_BUCKET': 'test-backups'}), \
                patch('django.conf.settings.DATABASES', {'default': {'NAME': db_path}}), \
                patch('google.cloud.storage.Client', return_value=client):
            out = StringIO()
            call_command('backup_db', stdout=out)
        client.bucket.assert_called_once_with('test-backups')
        blob_name = client.bucket.return_value.blob.call_args[0][0]
        upload = client.bucket.return_value.blob.return_value.upload_from_filename
        assert blob_name.startswith('db/db-') and upload.call_args.kwargs['if_generation_match'] == 0
        assert 'gs://test-backups/db/' in out.getvalue()
        print(f"✅ 上传到 gs://test-backups/{blob_name}（只新建，不覆盖已有备份）")

        with patch.dict(os.environ, {'DB_BACKUP_BUCKET': ''}), \
                patch('django.conf.settings.DATABASES', {'default': {'NAME': db_path}}):
            try:
                call_command('backup_db')
                raise AssertionError('should fail without DB_BACKUP_BUCKET')
            except CommandError as e:
                assert 'DB_BACKUP_BUCKET' in str(e)
        print("✅ 没设置 DB_BACKUP_BUCKET: 报错（不会悄悄跳过备份）")


if __name__ == '__main__':
    test_backup_includes_latest_writes()
    test_backup_command_uploads_without_overwriting()
