"""Consistent SQLite + configuration backups. Restore only into a new offline directory."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tarfile
import tempfile
from datetime import datetime, timezone
from uuid import uuid4


def inventory(path):
    with sqlite3.connect(f'file:{path}?mode=ro', uri=True) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise RuntimeError('SQLite integrity check failed')
        if db.execute('PRAGMA foreign_key_check').fetchone():
            raise RuntimeError('SQLite foreign key check failed')
        tables = {}
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            quoted = '"' + table.replace('"', '""') + '"'
            rows = sorted(json.dumps(list(row), default=str, separators=(',', ':')) for row in db.execute('SELECT * FROM ' + quoted))
            tables[table] = {'rows': len(rows), 'sha256': hashlib.sha256('\n'.join(rows).encode()).hexdigest()}
        return tables


def create(store, output_dir, keep=7):
    store, output_dir = Path(store), Path(output_dir)
    source = store / 'data/iii.db'
    if not source.is_file():
        raise RuntimeError('Existing database required')
    output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    name = 'taskflow-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid4().hex + '.tar.gz'
    destination = output_dir / name
    with tempfile.TemporaryDirectory(dir=output_dir) as temp:
        temp = Path(temp)
        snapshot = temp / 'database.sqlite'
        with sqlite3.connect(f'file:{source}?mode=ro', uri=True, timeout=30) as db, sqlite3.connect(snapshot) as backup:
            db.backup(backup, pages=256, sleep=0.1)
        files = {'database.sqlite': snapshot.read_bytes()}
        for path in sorted((store / 'config').glob('*.yaml')):
            if path.is_symlink():
                raise RuntimeError('Configuration symlinks are unsupported')
            files['config/' + path.name] = path.read_bytes()
        manifest = {'version': 1, 'created_at': datetime.now(timezone.utc).isoformat(),
                    'tables': inventory(snapshot),
                    'files': {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}}
        files['manifest.json'] = json.dumps(manifest, sort_keys=True).encode()
        archive = temp / 'archive.tar.gz'
        with tarfile.open(archive, 'w:gz') as tar:
            for name, data in files.items():
                entry = tarfile.TarInfo(name)
                entry.size, entry.mode = len(data), 0o600
                tar.addfile(entry, io.BytesIO(data))
        os.chmod(archive, 0o600)
        os.replace(archive, destination)
    if keep < 1:
        raise ValueError('Keep at least one backup')
    for old in sorted(output_dir.glob('taskflow-*.tar.gz'), key=lambda p: p.stat().st_mtime, reverse=True)[keep:]:
        old.unlink()
    return destination


def restore(archive, destination):
    destination = Path(destination)
    if destination.exists() and any(destination.iterdir()):
        raise RuntimeError('Restore destination must be empty and offline')
    with tarfile.open(archive, 'r:gz') as tar:
        files = {}
        for entry in tar:
            path = Path(entry.name)
            if not entry.isfile() or path.is_absolute() or '..' in path.parts or entry.name in files:
                raise RuntimeError('Unsafe archive entry')
            if entry.size > 100 * 1024 * 1024:
                raise RuntimeError('Backup member exceeds pilot limit')
            files[entry.name] = tar.extractfile(entry).read()
    manifest = json.loads(files.pop('manifest.json'))
    if manifest.get('version') != 1 or set(files) != set(manifest['files']):
        raise RuntimeError('Invalid backup manifest')
    for name, data in files.items():
        if name != 'database.sqlite' and not (name.startswith('config/') and len(Path(name).parts) == 2 and name.endswith('.yaml')):
            raise RuntimeError('Unexpected backup member')
        if hashlib.sha256(data).hexdigest() != manifest['files'][name]:
            raise RuntimeError('Backup checksum mismatch')
    destination.mkdir(parents=True, exist_ok=True, mode=0o700)
    (destination / 'data').mkdir(mode=0o700)
    (destination / 'config').mkdir(mode=0o700)
    for name, data in files.items():
        target = destination / ('data/iii.db' if name == 'database.sqlite' else name)
        target.write_bytes(data)
        os.chmod(target, 0o600)
    if inventory(destination / 'data/iii.db') != manifest['tables']:
        raise RuntimeError('Restored dataset differs from manifest')
    return manifest


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='operation', required=True)
    a = sub.add_parser('create'); a.add_argument('--store', required=True); a.add_argument('--output-dir', required=True)
    a = sub.add_parser('restore'); a.add_argument('--archive', required=True); a.add_argument('--destination', required=True)
    a = p.parse_args()
    if a.operation == 'create':
        print(create(a.store, a.output_dir))
    else:
        manifest = restore(a.archive, a.destination)
        print('Restore verified:', {name: item['rows'] for name, item in manifest['tables'].items()})
