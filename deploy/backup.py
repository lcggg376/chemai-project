"""Consistent, root-only backup for the Linux Compose deployment (Python 3.10+)."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import gzip
import io
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import subprocess
import tarfile
import tempfile
import time
import uuid


DATA_TARGET = '/app/chemai-backend/data'


class BackupError(Exception):
    pass


def command(args, cwd=None):
    result = subprocess.run(args, cwd=cwd, capture_output=True, check=False)
    if result.returncode:
        # Docker/Compose diagnostics can contain configuration values.
        raise BackupError('Required command failed: ' + args[0])
    return result.stdout.decode('utf-8').strip()


class DockerApp:
    def __init__(self, project):
        ids = command(['docker', 'compose', '--project-directory', str(project),
            '--env-file', str(project / '.env.production'), '-f', str(project / 'docker-compose.yml'),
            'ps', '--all', '--quiet', 'app']).splitlines()
        if len(ids) != 1:
            raise BackupError('Expected exactly one application container')
        self.cid = ids[0]

    def describe(self):
        mounts = json.loads(command(['docker', 'inspect', '--format', '{{json .Mounts}}', self.cid]))
        matches = [m for m in mounts if m['Destination'] == DATA_TARGET and m['Type'] == 'volume']
        if len(matches) != 1:
            raise BackupError('Expected the application named data volume')
        return {'source': matches[0]['Source'], 'volume': matches[0]['Name'],
                'running': command(['docker', 'inspect', '--format', '{{.State.Running}}', self.cid]) == 'true',
                'image': command(['docker', 'inspect', '--format', '{{.Image}}', self.cid])}

    def stop(self):
        command(['docker', 'stop', '--timeout', '90', self.cid])

    def start(self):
        command(['docker', 'start', self.cid])

    def wait_healthy(self):
        for _ in range(120):
            state = json.loads(command(['docker', 'inspect', '--format', '{{json .State}}', self.cid]))
            if state.get('Running') and state.get('Health', {}).get('Status') == 'healthy':
                return
            time.sleep(1)
        raise BackupError('Application did not become healthy after restart')


def check_database(path):
    if not path.is_file():
        raise BackupError('Expected SQLite database is missing')
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        if db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
            raise BackupError('SQLite integrity check failed')


def verify_archive(path, scratch_dir):
    # Read to gzip EOF to verify the compressed stream's CRC, too.
    with gzip.open(path, 'rb') as stream:
        while stream.read(1024 * 1024):
            pass
    with tempfile.TemporaryDirectory(prefix='verify-', dir=scratch_dir) as temporary:
        target = Path(temporary)
        with tarfile.open(path, 'r:gz') as archive:
            for name in ('env.production', 'docker-compose.yml', 'metadata.json'):
                if not archive.getmember(name).isfile():
                    raise BackupError('Required backup configuration is missing')
            # Restore only these exact database members into a fresh private
            # directory. Never extract arbitrary archive paths or production files.
            for suffix in ('', '-wal'):
                name = 'data/chemai.db' + suffix
                try:
                    member = archive.getmember(name)
                except KeyError:
                    if suffix:
                        continue
                    raise BackupError('Database is missing from archive') from None
                if not member.isfile():
                    raise BackupError('Invalid database archive member')
                with archive.extractfile(member) as source, (target / ('chemai.db' + suffix)).open('wb') as output:
                    shutil.copyfileobj(source, output)
        check_database(target / 'chemai.db')


def backup(project, destination, app=None, nginx=Path('/etc/nginx/sites-enabled/chemai')):
    project, destination = Path(project).resolve(), Path(destination).resolve()
    required = [project / '.env.production', project / 'docker-compose.yml', project / 'Dockerfile']
    if any(not p.is_file() for p in required):
        raise BackupError('Production configuration is incomplete')
    app = app or DockerApp(project)
    info = app.describe()
    source = Path(info['source']).resolve()
    if not source.is_dir() or destination == source or source in destination.parents:
        raise BackupError('Backup destination must be outside the data volume')
    destination.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name == 'posix':
        destination.chmod(0o700)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    name = 'chemai-auto-' + stamp + '-' + uuid.uuid4().hex[:8] + '.tar.gz'
    final = destination / name
    partial = destination / (name + '.partial')
    commit = subprocess.run(['git', '-C', str(project), 'rev-parse', 'HEAD'], capture_output=True)
    metadata = {'created_at_utc': stamp, 'volume': info['volume'], 'image': info['image'],
                'commit': commit.stdout.decode().strip() if commit.returncode == 0 else 'unknown'}
    # Set the restart obligation before stopping, so normal failures and handled
    # termination during stop/archive still attempt to restart the exact container.
    try:
        if info['running']:
            app.stop()
        check_database(source / 'chemai.db')
        with partial.open('xb') as output:
            if os.name == 'posix':
                os.fchmod(output.fileno(), 0o600)
            with tarfile.open(fileobj=output, mode='w:gz') as archive:
                archive.add(source, arcname='data')
                for path in required:
                    archive.add(path, arcname='env.production' if path.name == '.env.production' else path.name)
                if nginx and Path(nginx).is_file():
                    archive.add(Path(nginx).resolve(), arcname='nginx-chemai.conf')
                data = json.dumps(metadata, indent=2).encode()
                entry = tarfile.TarInfo('metadata.json')
                entry.size, entry.mode = len(data), 0o600
                archive.addfile(entry, io.BytesIO(data))
    finally:
        if info['running']:
            app.start()
            app.wait_healthy()
    # The app is back online before the archive/decompression/restore checks.
    verify_archive(partial, destination)
    partial.rename(final)
    return final


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-dir', type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument('--backup-dir', type=Path, default=Path('/root/chemai-backups/current'))
    args = parser.parse_args()
    os.umask(0o077)
    def interrupted(*_):
        raise BackupError('Backup interrupted')
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        import fcntl  # Linux server only; the backup/restore core is tested separately.
        args.backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (args.backup_dir / '.backup.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = backup(args.project_dir, args.backup_dir)
        print('Verified backup: ' + str(result))
        return 0
    except Exception as error:
        # Do not print subprocess output, environment files or database values.
        print('Backup failed: ' + (str(error) if isinstance(error, BackupError) else type(error).__name__))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
