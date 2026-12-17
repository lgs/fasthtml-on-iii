import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('init_env', ROOT / 'deploy/ovhcloud/init_env.py')
env = importlib.util.module_from_spec(spec)
spec.loader.exec_module(env)


class Credentials(unittest.TestCase):
    def test_create_private_and_never_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'runtime.env'
            cmd = [sys.executable, str(ROOT / 'deploy/ovhcloud/init_env.py'), '--domain', 'tasks.example.com', '--email', 'owner@example.com', '--output', str(path)]
            subprocess.run(cmd, check=True, capture_output=True)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            values = env.read_env(path)
            self.assertGreaterEqual(len(values['TASKFLOW_SESSION_SECRET']), 32)
            original = path.read_bytes()
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertEqual(path.read_bytes(), original)

    def test_invalid_domain_and_injection_rejected(self):
        good = dict(TASKFLOW_DOMAIN='tasks.example.com', ACME_EMAIL='owner@example.com', TASKFLOW_ADMIN_EMAIL='owner@example.com', TASKFLOW_ADMIN_PASSWORD='a'*24, TASKFLOW_SESSION_SECRET='b'*48, TASKFLOW_INVITE_SECRET='c'*48)
        for domain in ('https://tasks.example.com', 'localhost', '-tasks.example.com', 'tasks.example.com;id', 'tasks..example.com'):
            with self.assertRaises(ValueError):
                env.validate({**good, 'TASKFLOW_DOMAIN': domain})
        for password in ('short', 'a'*32+'\nBAD=value', '$(touch /tmp/pwned)'+'a'*24):
            with self.assertRaises(ValueError):
                env.validate({**good, 'TASKFLOW_ADMIN_PASSWORD': password})

    def test_duplicate_keys_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'env'
            path.write_text('TASKFLOW_DOMAIN=a.example.com\nTASKFLOW_DOMAIN=b.example.com\n')
            with self.assertRaises(ValueError):
                env.read_env(path)


class Archive(unittest.TestCase):
    def test_required_source_and_secret_boundary(self):
        spec = importlib.util.spec_from_file_location('source_files', ROOT / 'deploy/ovhcloud/source_files.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for path in ('db/backup.py', 'db/migrate.py', 'config.yaml', 'deploy/railway/backup_remote.py'):
            self.assertTrue(module.allowed(path), path)
        for path in ('.env.ovhcloud', 'workers/ui/.env', 'data/iii.db', 'config/http.yaml', 'backup-pre-0.24.4/db/backup.py', 'workers/ui/.venv/bin/python', 'deploy/ovhcloud/runtime.env', 'deploy/ovhcloud/.release.env', '.ssh/key', 'server.key', 'cert.p12', 'id_ed25519', 'db/prod.sqlite'):
            self.assertFalse(module.allowed(path), path)


class Invitations(unittest.TestCase):
    def test_vps_origin_and_private_file(self):
        import os
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'invite.txt'
            cmd = [sys.executable, str(ROOT / 'deploy/railway/invite.py'), '--email', 'person@example.com', '--base-url', 'https://tasks.example.com', '--output', str(output)]
            subprocess.run(cmd, check=True, capture_output=True, env={**os.environ, 'TASKFLOW_INVITE_SECRET': 'test-only-placeholder-secret-32-characters'})
            self.assertTrue(output.read_text().startswith('Signup: https://tasks.example.com/signup\n'))
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)
            for origin in ('http://tasks.example.com', 'https://user:password@tasks.example.com', 'https://tasks.example.com/?token=test'):
                bad = cmd.copy(); bad[bad.index('--base-url') + 1] = origin
                self.assertNotEqual(subprocess.run(bad, capture_output=True).returncode, 0)


if __name__ == '__main__':
    unittest.main()
