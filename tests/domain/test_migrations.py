import importlib.util
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('domain_migrate', ROOT / 'db/migrate.py')
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)

class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name) / 'test.sqlite')

    def test_clean_and_repeat(self):
        migration.migrate(self.path)
        migration.migrate(self.path)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM domain_schema_migrations').fetchone()[0], len(list(migration.MIGRATIONS.glob("[0-9]*_*.sql"))))
            self.assertEqual(db.execute('SELECT token FROM domain_write_lock').fetchone()[0], 0)
            self.assertIn('version', [r[1] for r in db.execute('PRAGMA table_info(tasks)')])

    def test_legacy_upgrade_preserves_tasks_and_audit(self):
        with sqlite3.connect(self.path) as db:
            db.executescript((ROOT / 'db/migrations/001_init.sql').read_text())
            db.execute("INSERT INTO tasks VALUES ('t','tenant','title',0,'old-key','now','now')")
            db.execute('CREATE TABLE audit_log (id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, action TEXT NOT NULL, task_id TEXT, payload_json TEXT NOT NULL, created_at TEXT NOT NULL)')
            db.execute("INSERT INTO audit_log VALUES ('a','tenant','created','t','{}','now')")
        migration.migrate(self.path)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute('SELECT id,version,idempotency_key FROM tasks').fetchone(), ('t',1,'old-key'))
            self.assertEqual(db.execute('SELECT id,actor_user_id,event_seq FROM audit_log').fetchone(), ('a','legacy:unknown',None))
            with self.assertRaisesRegex(sqlite3.IntegrityError,'immutable'):
                db.execute('DELETE FROM audit_log')

    def test_failed_upgrade_rolls_back_every_statement(self):
        with sqlite3.connect(self.path) as db:
            db.executescript((ROOT / 'db/migrations/001_init.sql').read_text())
            # Unsupported drift: fail partway through 002; no partial upgrade remains.
            db.execute('CREATE TABLE task_commands (unexpected TEXT)')
        with self.assertRaises(sqlite3.OperationalError):
            migration.migrate(self.path)
        with sqlite3.connect(self.path) as db:
            self.assertNotIn('version', [r[1] for r in db.execute('PRAGMA table_info(tasks)')])
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='domain_write_lock'").fetchone())
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='domain_schema_migrations'").fetchone())

    def test_checksum_drift_fails_closed(self):
        migration.migrate(self.path)
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE domain_schema_migrations SET checksum='tampered' WHERE version=1")
        with self.assertRaisesRegex(RuntimeError,'checksum mismatch'):
            migration.migrate(self.path)

    def test_clean_migration_parse_failure_is_atomic(self):
        fake = Path(self.temp.name) / 'migrations'
        fake.mkdir()
        (fake / '001_bad.sql').write_text('CREATE TABLE partial (id INTEGER);\nnot complete')
        with patch.object(migration, 'MIGRATIONS', fake), self.assertRaisesRegex(RuntimeError,'incomplete SQL'):
            migration.migrate(self.path)
        with sqlite3.connect(self.path) as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='partial'").fetchone())

if __name__ == '__main__':
    unittest.main()
