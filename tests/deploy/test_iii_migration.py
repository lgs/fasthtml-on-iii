"""Production keeps the 0.26 database dependency without enabling host VMs."""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[2]


class PrepareMigrationTests(unittest.TestCase):
    def test_native_dependency_closure_and_lock(self):
        source = (ROOT / 'deploy/railway/prepare.py').read_text()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ('config.yaml', 'worker-compose.yaml', 'worker-compose.lock', 'workers/ui/iii.worker.yaml'):
                destination = root / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, destination)
            with patch('pathlib.Path', return_value=root):
                exec(compile(source, 'prepare.py', 'exec'), {})
            manifest = yaml.safe_load((root / 'worker-compose.yaml').read_text())
            lock = yaml.safe_load((root / 'worker-compose.lock').read_text())
            self.assertNotIn('cloud', manifest)
            self.assertEqual(yaml.safe_load((ROOT / 'worker-compose.yaml').read_text())['cloud']['healthcheck']['path'], '/healthz')
            workers = manifest['containers']
            self.assertEqual(set(workers), {'cron', 'queue', 'state', 'http', 'database', 'secrets', 'auth', 'tasks', 'audit', 'ui', 'stream-edge'})
            self.assertEqual(set(lock['containers']), {name for name, worker in workers.items() if worker['worker'].startswith('package://')})
            engine = yaml.safe_load((root / 'config.yaml').read_text())
            self.assertNotIn('sandbox', engine)
            self.assertEqual([worker['name'] for worker in engine['workers']], ['iii-worker-manager'])
            self.assertNotIn('runtime', yaml.safe_load((root / 'workers/ui/iii.worker.yaml').read_text()))
            for name, worker in workers.items():
                self.assertFalse(set(worker.get('start_after', [])) - set(workers), name)
                if worker['worker'].startswith('package://'):
                    entry = lock['containers'][name]
                    self.assertEqual(str(worker['version']), str(entry['requested']))
                    self.assertTrue(entry['resolved']['version'])
                    if worker['version'] != 'latest':
                        self.assertEqual(str(worker['version']), str(entry['resolved']['version']))


if __name__ == '__main__':
    unittest.main()
