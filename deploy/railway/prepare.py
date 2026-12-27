"""Adapt the host manifest inside the Railway image; never edit host runtime files."""
from pathlib import Path
import yaml

root = Path('/app')
engine = yaml.safe_load((root / 'config.yaml').read_text())
# Native production workers do not need the host's VM adapter/router.
engine.pop('sandbox', None)
engine['workers'] = [
    {'name': 'iii-worker-manager', 'config': {'host': '127.0.0.1', 'port': 49134}},
]
(root / 'config.yaml').write_text(yaml.safe_dump(engine, sort_keys=False))
manifest = yaml.safe_load((root / 'worker-compose.yaml').read_text())
# The pinned native iii 0.26.0 CLI does not accept Cloud deployment settings.
manifest.pop('cloud', None)
# Deploy only TaskFlow's dependency closure. The host's agent stack remains
# available locally; it is not needed by the production web application.
required = {'cron', 'queue', 'state', 'http', 'database', 'secrets',
            'auth', 'tasks', 'audit', 'ui', 'stream-edge'}
manifest['containers'] = {name: worker for name, worker in manifest['containers'].items()
                          if name in required}
assert set(manifest['containers']) == required
for name, worker in manifest['containers'].items():
    missing = set(worker.get('start_after', [])) - required
    if missing:
        raise RuntimeError(f'{name} requires omitted workers: {sorted(missing)}')
lock = yaml.safe_load((root / 'worker-compose.lock').read_text())
lock['containers'] = {name: worker for name, worker in lock['containers'].items()
                      if name in required}
lock['graphs'] = {name: graph for name, graph in lock.get('graphs', {}).items()
                  if name in required}
(root / 'worker-compose.lock').write_text(yaml.safe_dump(lock, sort_keys=False))
manifest['containers']['auth'].pop('env_file', None)  # Production injects its own credentials.
auth_env = manifest['containers']['auth'].setdefault('environment', {})
for key in ('TASKFLOW_ADMIN_EMAIL', 'TASKFLOW_ADMIN_PASSWORD', 'TASKFLOW_POSTGRES_URL', 'TASKFLOW_INVITE_SECRET'):
    auth_env.pop(key, None)  # Railway injects its own settings; no cloud release config.
auth_env.update(TASKFLOW_DEMO_MODE='0')
for name in ('auth', 'tasks', 'audit'):
    manifest['containers'][name].setdefault('environment', {})['DOMAIN_DB_DIALECT'] = 'sqlite'
manifest['containers']['http']['config_override'] = {'host': '0.0.0.0', 'port': 3111}
ui = manifest['containers']['ui']
ui.pop('env_file', None)  # Railway injects TASKFLOW_SESSION_SECRET at runtime.
ui.setdefault('environment', {}).update({
    'HTTP_EDGE_URL': 'http://127.0.0.1:3111',
    'TASKFLOW_ENV': 'production',
    'DOMAIN_DB_DIALECT': 'sqlite',
    'UV_PROJECT_ENVIRONMENT': '/app/workers/ui/.venv',
    'OTEL_ENABLED': 'false',
})
manifest['containers']['database']['config_override'] = {
    'databases': {'primary': {'url': 'sqlite:./data/iii.db'}}
}
(root / 'worker-compose.yaml').write_text(yaml.safe_dump(manifest, sort_keys=False))
worker = root / 'workers/ui/iii.worker.yaml'
config = yaml.safe_load(worker.read_text())
config.pop('runtime', None)  # Use native processes; Railway requires no microVM.
worker.write_text(yaml.safe_dump(config, sort_keys=False))
