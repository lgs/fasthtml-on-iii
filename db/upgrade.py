"""Back up, migrate, and verify an existing offline TaskFlow SQLite database."""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
from uuid import uuid4

from migrate import migrate


def upgrade(path, backup_dir, *, writers_stopped=False):
    if not writers_stopped:
        raise ValueError('Stop all database writers, then pass --writers-stopped')
    path = Path(path).resolve(strict=True)
    if not path.is_file():
        raise ValueError('An existing SQLite database file is required')
    backup_dir = Path(backup_dir).resolve()
    backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    name = 'pre-migration-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid4().hex + '.sqlite'
    backup = backup_dir / name
    fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as source, sqlite3.connect(backup) as target:
        source.backup(target)
        if target.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise RuntimeError('Backup integrity check failed; migration not started')
    print(f'Backup: {backup}', flush=True)
    migrate(str(path))
    with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise RuntimeError('Post-migration integrity check failed')
        if db.execute('PRAGMA foreign_key_check').fetchone():
            raise RuntimeError('Post-migration foreign key check failed')
        columns = {r[1] for r in db.execute('PRAGMA table_info(invitation_requests)')}
        if not {'sandbox_access', 'repository_access'} <= columns:
            raise RuntimeError('Invitation access columns missing')
        versions = [r[0] for r in db.execute('SELECT version FROM domain_schema_migrations ORDER BY version')]
    print(f'PASS: migrations {versions}; integrity and invitation access columns verified')
    return backup


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sqlite', required=True, help='Existing offline database; never a placeholder path')
    parser.add_argument('--backup-dir', required=True, help='Private directory for pre-migration SQLite snapshots')
    parser.add_argument('--writers-stopped', action='store_true', help='Confirm all writers are stopped; this script does not stop services')
    args = parser.parse_args()
    try:
        upgrade(args.sqlite, args.backup_dir, writers_stopped=args.writers_stopped)
    except (ValueError, OSError, sqlite3.Error, RuntimeError) as exc:
        parser.exit(1, f'Upgrade failed: {exc}. Keep writers stopped and inspect the backup before recovery.\n')
