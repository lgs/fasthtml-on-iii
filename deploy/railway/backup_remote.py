"""Download and verify a consistent production backup to a private off-volume store."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'db'))
from backup import restore

PROJECT = 'd7322eb7-825a-4d21-97b0-105c161a2d64'
ENVIRONMENT = 'a880690a-0980-4256-b807-01afcfc96e64'
SERVICE = '33335cbb-e2ab-4133-b029-eede0e0456f0'


def download(destination, identity, railway='railway', keep=7):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True, mode=0o700)
    destination.chmod(0o700)
    env = {**os.environ, 'RAILWAY_CALLER': 'skill:use-railway@1.6.1',
           'RAILWAY_AGENT_SESSION': 'taskflow-scheduled-backup'}
    scope = [railway, 'ssh', '--project', PROJECT, '--environment', ENVIRONMENT,
             '--service', SERVICE, '--identity-file', str(identity), '--']
    def remote(code):
        result = subprocess.run(scope + ['python', '-c', code], env=env,
                                capture_output=True, text=True, timeout=180)
        if result.returncode:
            raise RuntimeError('Production backup SSH failed: ' + result.stderr[-400:])
        return result.stdout.strip()
    source = base64.b64encode((Path(__file__).resolve().parents[2] / 'db/backup.py').read_bytes()).decode()
    receipt = json.loads(remote("import base64,json,hashlib;from pathlib import Path;namespace={'__name__':'backup_tool'};exec(base64.b64decode(" + repr(source) + "),namespace);p=namespace['create'](Path('/var/lib/taskflow'),Path('/tmp/taskflow-export-backups'),keep=2);print(json.dumps({'name':p.name,'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size}))"))
    if receipt['bytes'] > 50 * 1024 * 1024:
        raise RuntimeError('Backup exceeds the bounded pilot download size')
    encoded = remote('import base64;print(base64.b64encode(open(' + repr(receipt['path']) + ",'rb').read()).decode())")
    data = base64.b64decode(encoded, validate=True)
    if len(data) != receipt['bytes'] or hashlib.sha256(data).hexdigest() != receipt['sha256']:
        raise RuntimeError('Off-volume backup checksum mismatch')
    with tempfile.TemporaryDirectory() as temp:
        archive = Path(temp) / 'backup.tar.gz'; archive.write_bytes(data)
        manifest = restore(archive, Path(temp) / 'restore')
    target = destination / receipt['name']
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as output:
        output.write(data)
    for old in sorted(destination.glob('taskflow-*.tar.gz'), key=lambda p: p.stat().st_mtime, reverse=True)[keep:]:
        old.unlink()
    print('Verified off-volume backup:', target)
    print('Restored table counts:', {name: record['rows'] for name, record in manifest['tables'].items()})
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--identity', type=Path, required=True)
    parser.add_argument('--railway', default='railway')
    args = parser.parse_args()
    download(args.destination, args.identity, args.railway)
