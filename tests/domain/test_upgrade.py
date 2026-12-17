"""Exercise the operator script through its actual command-line interface."""
import hashlib
from pathlib import Path
import sqlite3
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def run_upgrade(path, backups, *flags):
    return subprocess.run([sys.executable, str(ROOT / 'db/upgrade.py'), '--sqlite', str(path),
                           '--backup-dir', str(backups), *flags], capture_output=True, text=True)


def test_upgrade_existing_requests_backup_and_repeat(tmp_path):
    path = tmp_path / 'existing.sqlite'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE domain_schema_migrations (version INTEGER PRIMARY KEY, checksum TEXT NOT NULL, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
        for file in sorted((ROOT / 'db/migrations').glob('00[1-4]_*.sql')):
            sql = file.read_text()
            db.executescript(sql)
            db.execute('INSERT INTO domain_schema_migrations(version,checksum) VALUES (?,?)',
                       (int(file.name.split('_')[0]), hashlib.sha256(sql.encode()).hexdigest()))
            db.commit()
        db.execute("INSERT INTO invitation_requests(id,email,created_at) VALUES ('r','visitor@example.com','now')")
    backups = tmp_path / 'backups'
    result = run_upgrade(path, backups, '--writers-stopped')
    assert result.returncode == 0, result.stderr
    assert 'PASS:' in result.stdout
    backup = next(backups.glob('*.sqlite'))
    assert backup.stat().st_mode & 0o077 == 0
    with sqlite3.connect(backup) as db:
        assert 'sandbox_access' not in {r[1] for r in db.execute('PRAGMA table_info(invitation_requests)')}
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT sandbox_access,repository_access FROM invitation_requests').fetchone() == (1, 0)
    assert run_upgrade(path, backups, '--writers-stopped').returncode == 0


def test_upgrade_refuses_missing_path_and_unconfirmed_writers(tmp_path):
    path = tmp_path / 'missing.sqlite'
    assert run_upgrade(path, tmp_path / 'backups').returncode != 0
    assert run_upgrade(path, tmp_path / 'backups', '--writers-stopped').returncode != 0
    assert not path.exists()
