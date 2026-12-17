import importlib.util
from pathlib import Path
import sqlite3
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT/'db'/f'{name}.py')
    result = importlib.util.module_from_spec(spec); spec.loader.exec_module(result); return result
backup, migrate = module('backup'), module('migrate')

class BackupTests(unittest.TestCase):
    def test_backup_restores_snapshot_with_users_tasks_audit_and_config(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); store = root/'source'; (store/'data').mkdir(parents=True); (store/'config').mkdir()
            path = store/'data/iii.db'; migrate.migrate(str(path))
            with sqlite3.connect(path) as db:
                db.execute('PRAGMA journal_mode=WAL')
                db.execute("INSERT INTO users VALUES ('u','pilot@example.com','t-demo','hash','now')")
                db.execute("INSERT INTO tasks(id,tenant_id,title,done,version,created_at,updated_at) VALUES ('t','t-demo','restore evidence',0,1,'now','now')")
            (store/'config/default-http.yaml').write_text('value:\n  port: 3111\n')
            archive = backup.create(store, root/'backups')
            expected = backup.inventory(path)
            with sqlite3.connect(path) as db: db.execute("UPDATE tasks SET title='later mutation' WHERE id='t'")
            destination = root/'restore'
            manifest = backup.restore(archive, destination)
            self.assertEqual(manifest['tables'], expected)
            self.assertEqual(backup.inventory(destination/'data/iii.db'), expected)
            self.assertEqual((destination/'config/default-http.yaml').read_text(), 'value:\n  port: 3111\n')
            self.assertEqual(archive.stat().st_mode & 0o777, 0o600)
            with self.assertRaisesRegex(RuntimeError,'empty'): backup.restore(archive, destination)

    def test_retention_preserves_latest_backups(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); (root/'data').mkdir(); migrate.migrate(str(root/'data/iii.db'))
            for _ in range(4): latest = backup.create(root, root/'backups', keep=2)
            self.assertTrue(latest.exists())
            self.assertEqual(len(list((root/'backups').glob('taskflow-*.tar.gz'))), 2)
