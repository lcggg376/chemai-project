"""Exercise real SQLite/filesystem backup and recovery with a fake Docker app."""
import importlib.util
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tarfile
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('chemai_backup', Path(__file__).resolve().parents[2] / 'deploy/backup.py')
backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backup)


class App:
    def __init__(self, data, running=True):
        self.data, self.running = data, running
        self.stopped, self.started = 0, 0

    def describe(self):
        return {'source':str(self.data), 'running':self.running, 'volume':'test-volume', 'image':'test-image'}

    def stop(self):
        self.stopped += 1
        self.running = False

    def start(self):
        self.started += 1
        self.running = True

    def wait_healthy(self):
        assert self.running


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.project, self.data, self.out = [self.root / n for n in ('project', 'data', 'backups')]
        self.project.mkdir()
        self.data.mkdir()
        for name in ('.env.production', 'docker-compose.yml', 'Dockerfile'):
            (self.project / name).write_bytes(b'fixture configuration\n')
        self.private = self.data / 'ocr-private'
        self.private.mkdir()
        (self.private / 'sheet.png').write_bytes(b'original private image')
        self.db = sqlite3.connect(self.data / 'chemai.db')
        self.addCleanup(self.db.close)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('CREATE TABLE records (value TEXT)')
        self.db.execute("INSERT INTO records VALUES ('latest committed row')")
        self.db.commit()
        self.app = App(self.data)

    def run_backup(self):
        return backup.backup(self.project, self.out, self.app, nginx=None)

    def test_complete_archive_restores_committed_wal_and_private_files(self):
        archive_path = self.run_backup()
        self.assertEqual((self.app.stopped, self.app.started), (1, 1))
        self.assertTrue(self.app.running)
        self.assertFalse(list(self.out.glob('*.partial')))
        backup.verify_archive(archive_path, self.out)
        restore = self.root / 'restore'
        restore.mkdir()
        with tarfile.open(archive_path, 'r:gz') as archive:
            self.assertEqual(archive.extractfile('data/ocr-private/sheet.png').read(), b'original private image')
            self.assertEqual(archive.extractfile('env.production').read(), b'fixture configuration\n')
            for name in ('chemai.db', 'chemai.db-wal'):
                (restore / name).write_bytes(archive.extractfile('data/' + name).read())
        with closing(sqlite3.connect(restore / 'chemai.db')) as db:
            self.assertEqual(db.execute('SELECT value FROM records').fetchall(), [('latest committed row',)])
        if os.name == 'posix':
            self.assertEqual(archive_path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(self.out.stat().st_mode & 0o777, 0o700)

    def test_already_stopped_app_is_not_started(self):
        self.app.running = False
        self.run_backup()
        self.assertEqual((self.app.stopped, self.app.started), (0, 0))
        self.assertFalse(self.app.running)

    def test_archive_failure_restarts_app_without_publishing_backup(self):
        with patch.object(backup.tarfile, 'open', side_effect=OSError('simulated disk failure')):
            with self.assertRaises(OSError):
                self.run_backup()
        self.assertTrue(self.app.running)
        self.assertEqual(self.app.started, 1)
        self.assertFalse(list(self.out.glob('*.tar.gz')))

    def test_failed_restore_check_does_not_publish_partial_archive(self):
        with patch.object(backup, 'verify_archive', side_effect=backup.BackupError('invalid archive')):
            with self.assertRaises(backup.BackupError):
                self.run_backup()
        self.assertTrue(self.app.running)
        self.assertFalse(list(self.out.glob('*.tar.gz')))

    def test_corrupt_database_fails_and_restarts_app(self):
        self.db.close()
        for name in ('chemai.db', 'chemai.db-wal', 'chemai.db-shm'):
            path = self.data / name
            if path.exists():
                path.unlink()
        (self.data / 'chemai.db').write_bytes(b'not a SQLite database')
        with self.assertRaises(sqlite3.DatabaseError):
            self.run_backup()
        self.assertTrue(self.app.running)
        self.assertEqual(self.app.started, 1)

    def test_destination_inside_volume_is_rejected_before_stop(self):
        with self.assertRaises(backup.BackupError):
            backup.backup(self.project, self.data / 'nested', self.app, nginx=None)
        self.assertEqual((self.app.stopped, self.app.started), (0, 0))

    def test_missing_configuration_is_rejected_before_stop(self):
        (self.project / '.env.production').unlink()
        with self.assertRaises(backup.BackupError):
            self.run_backup()
        self.assertEqual((self.app.stopped, self.app.started), (0, 0))

    def test_corrupted_compressed_archive_is_rejected(self):
        path = self.run_backup()
        raw = path.read_bytes()
        path.write_bytes(raw[:-5])
        with self.assertRaises((EOFError, OSError)):
            backup.verify_archive(path, self.out)

    def test_interrupted_stop_still_attempts_restart(self):
        with patch.object(self.app, 'stop', side_effect=backup.BackupError('interrupted')):
            with self.assertRaises(backup.BackupError):
                self.run_backup()
        self.assertEqual(self.app.started, 1)
        self.assertTrue(self.app.running)

    def test_interrupted_archive_still_restarts_application(self):
        with patch.object(backup.tarfile, 'open', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.run_backup()
        self.assertEqual(self.app.started, 1)
        self.assertTrue(self.app.running)

    def test_unhealthy_restart_does_not_report_verified_archive(self):
        with patch.object(self.app, 'wait_healthy', side_effect=backup.BackupError('unhealthy')):
            with self.assertRaises(backup.BackupError):
                self.run_backup()
        self.assertEqual(self.app.started, 1)
        self.assertFalse(list(self.out.glob('*.tar.gz')))


if __name__ == '__main__':
    unittest.main()
