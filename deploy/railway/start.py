"""Supervise engine and Compose in one Railway container, with persistent storage."""
import os
import json
import hashlib
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
import signal
import subprocess
import sys
import time
import yaml

sys.path.insert(0, str(Path('/app/db')))
from backup import create as create_backup

ROOT = Path('/app')
STORE = Path('/var/lib/taskflow')
children = []
READY = Path("/tmp/taskflow-deployment-ready")


def stop(*_):
    READY.unlink(missing_ok=True)
    for child in reversed(children):
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGTERM)
    deadline = time.monotonic() + 25
    for child in reversed(children):
        try:
            child.wait(timeout=max(0.1, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait()


def spawn(args):
    child = subprocess.Popen(args, cwd=ROOT, start_new_session=True)
    children.append(child)
    return child


def main():
    READY.unlink(missing_ok=True)
    secret = os.environ.get('TASKFLOW_SESSION_SECRET', '')
    if len(secret) < 32:
        raise RuntimeError('TASKFLOW_SESSION_SECRET must contain at least 32 characters')
    if not os.path.ismount(STORE):
        if os.environ.get('TASKFLOW_ALLOW_EPHEMERAL_STORAGE') != '1':
            raise RuntimeError('Mount persistent storage at /var/lib/taskflow')
        print('WARNING: ephemeral storage enabled; all database and config data will be lost on restart.', flush=True)
    for name in ('data', 'config'):
        (STORE / name).mkdir(parents=True, exist_ok=True)
    # Snapshot the old schema before migrations; no worker is running yet.
    if (STORE / 'data/iii.db').exists():
        create_backup(STORE, STORE / 'backups')
    # Saved engine settings override first-boot seeds. Enforce the private
    # listener boundary on every deployment, preserving unrelated settings.
    for name, port in (('iii-worker-manager', 49134),):
        path = STORE / 'config' / f'{name}.yaml'
        if path.exists():
            saved = yaml.safe_load(path.read_text())
            saved.setdefault('value', {}).update(host='127.0.0.1', port=port)
            path.write_text(yaml.safe_dump(saved, sort_keys=False))
            path.chmod(0o600)
    observability = STORE / 'config/iii-observability.yaml'
    saved = yaml.safe_load(observability.read_text()) if observability.exists() else {
        'id': 'iii-observability', 'name': 'Observability', 'description': 'Pilot observability settings', 'value': {}}
    saved.setdefault('value', {}).update(json.loads((ROOT / 'deploy/railway/observability.json').read_text()))
    observability.write_text(yaml.safe_dump(saved, sort_keys=False))
    observability.chmod(0o600)
    # Migrations run before any worker/writer starts. Railway uses one replica,
    # with deployment overlap disabled for the SQLite volume.
    subprocess.run([sys.executable, 'db/migrate.py', '--sqlite', str(STORE / 'data/iii.db')], cwd=ROOT, check=True)
    email = os.environ.get('TASKFLOW_ADMIN_EMAIL', '').strip().lower()
    password = os.environ.get('TASKFLOW_ADMIN_PASSWORD', '')
    with sqlite3.connect(STORE / 'data/iii.db') as db:
        if email and not db.execute('SELECT 1 FROM users WHERE email=?', (email,)).fetchone():
            if len(password) < 16:
                raise RuntimeError('Initial TASKFLOW_ADMIN_PASSWORD must contain at least 16 characters')
            salt = os.urandom(16)
            key = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1, dklen=64)
            stored = f'scrypt$16384$8$1${salt.hex()}${key.hex()}'
            db.execute('INSERT INTO users(id,email,tenant_id,password_hash,created_at) VALUES(?,?,?,?,?)',
                       (str(uuid.uuid4()), email, 't-demo', stored, datetime.now(timezone.utc).isoformat()))
        if not db.execute('SELECT 1 FROM users LIMIT 1').fetchone():
            raise RuntimeError('Set TASKFLOW_ADMIN_EMAIL and TASKFLOW_ADMIN_PASSWORD to provision the first user')
    os.environ['III_URL'] = 'ws://127.0.0.1:49134'
    os.environ['HTTP_EDGE_URL'] = 'http://127.0.0.1:3111'
    os.environ['TASKFLOW_ENV'] = 'production'
    os.environ['TASKFLOW_DEPLOYMENT_READY_FILE'] = str(READY)
    engine = spawn(['/usr/local/bin/iii', '--no-update-check', '--config', 'config.yaml'])
    for _ in range(60):
        if engine.poll() is not None:
            raise RuntimeError('Engine exited during startup')
        probe = subprocess.run(['/usr/local/bin/iii', 'call', 'configuration::list', '--engine', os.environ['III_URL'], '--timeout-ms', '1000'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        if probe.returncode == 0:
            break
        time.sleep(1)
    else:
        raise RuntimeError('Engine readiness timed out')
    listeners = {int(line.split()[1].split(':')[1], 16): line.split()[1].split(':')[0]
                 for line in Path('/proc/net/tcp').read_text().splitlines()[1:]
                 if line.split()[3] == '0A'}
    if listeners.get(49134) != '0100007F' or 3112 in listeners:
        raise RuntimeError('Management must bind only to loopback and the legacy stream listener must be absent')
    spawn(['/usr/local/bin/iii', 'compose', '--engine', os.environ['III_URL'], '--up', '--frozen', '--file', 'worker-compose.yaml'])
    deadline = time.monotonic() + 180
    ready_once = False
    recovery_attempts = 0
    next_backup = 0
    while all(child.poll() is None for child in children):
        time.sleep(5)
        status = subprocess.run(['/usr/local/bin/iii', 'call', 'compose::status', '--engine', os.environ['III_URL'], 'file=/app/worker-compose.yaml', '--timeout-ms', '3000'], capture_output=True, text=True, timeout=10)
        if status.returncode != 0:
            if ready_once or time.monotonic() > deadline:
                raise RuntimeError('Compose status unavailable')
            continue
        containers = json.loads(status.stdout)['containers']
        if any(c.get('state') == 'failed' for c in containers):
            failed = [c['container'] for c in containers if c.get('state') == 'failed']
            if ready_once or recovery_attempts >= 2 or time.monotonic() > deadline:
                raise RuntimeError(f'Required workers failed: {failed}')
            # A configuration schema can register before its saved value finishes
            # loading on boot. Reconcile failed workers after configuration is live.
            recovery_attempts += 1
            print(f'Reconciling startup workers: {failed}', flush=True)
            subprocess.run(['/usr/local/bin/iii', 'call', 'compose::up', '--engine', os.environ['III_URL'], 'file=/app/worker-compose.yaml', '--timeout-ms', '90000'], capture_output=True, text=True, timeout=95, check=True)
            continue
        ready = bool(containers) and all(c.get('state') == 'ready' for c in containers)
        if ready:
            ready_once = True
            READY.touch()
            if time.monotonic() >= next_backup:
                # Online SQLite backup captures a transactionally consistent DB;
                # the provider volume snapshot is a separate protection layer.
                create_backup(STORE, STORE / 'backups')
                next_backup = time.monotonic() + 86400
        elif ready_once or time.monotonic() > deadline:
            raise RuntimeError('Required workers are not ready')
    raise RuntimeError('Engine or Compose exited; restarting the container')


if __name__ == '__main__':
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: sys.exit(0))
    try:
        main()
    finally:
        stop()
