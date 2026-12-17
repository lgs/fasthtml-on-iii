"""Offline, atomic, checksummed SQLite migrations. Never runs on worker startup."""
import argparse
import hashlib
import sqlite3
from pathlib import Path

MIGRATIONS = Path(__file__).with_name('migrations')

def migrate(path: str) -> None:
    if sqlite3.sqlite_version_info < (3, 35, 0):
        raise RuntimeError('SQLite >= 3.35 required')
    db = sqlite3.connect(path, isolation_level=None)
    try:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS domain_schema_migrations (version INTEGER PRIMARY KEY, checksum TEXT NOT NULL, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
        for file in sorted(MIGRATIONS.glob('[0-9]*_*.sql')):
            version = int(file.name.split('_')[0])
            source = file.read_text()
            checksum = hashlib.sha256(source.encode()).hexdigest()
            row = db.execute('SELECT checksum FROM domain_schema_migrations WHERE version=?', (version,)).fetchone()
            if row:
                if row[0] != checksum:
                    raise RuntimeError(f'migration checksum mismatch: {file.name}')
                continue
            # executescript implicitly commits! Parse complete SQL statements instead.
            statement = ''
            for line in source.splitlines(keepends=True):
                statement += line
                if sqlite3.complete_statement(statement):
                    db.execute(statement)
                    statement = ''
            if statement.strip():
                raise RuntimeError(f'incomplete SQL: {file.name}')
            db.execute('INSERT INTO domain_schema_migrations(version,checksum) VALUES (?,?)', (version, checksum))
        db.execute('COMMIT')
    except BaseException:
        if db.in_transaction:
            db.execute('ROLLBACK')
        raise
    finally:
        db.close()

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sqlite', required=True, help='Explicit offline database path (back up first)')
    migrate(parser.parse_args().sqlite)
