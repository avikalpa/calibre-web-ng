"""Exercise database backup and activation/rollback using isolated files."""
import importlib.util
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

root = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('update_installation', root / 'scripts/update-installation.py')
updater = importlib.util.module_from_spec(spec)
spec.loader.exec_module(updater)


class UpdateTest(unittest.TestCase):
    def test_database_backup_is_consistent(self):
        with tempfile.TemporaryDirectory() as directory:
            source, dest = Path(directory) / 'source.db', Path(directory) / 'backup.db'
            with closing(sqlite3.connect(source)) as db, db:
                db.execute('create table notes (value text)')
                db.execute('insert into notes values (?)', ('original',))
            updater.backup_database(source, dest)
            with closing(sqlite3.connect(source)) as db, db:
                db.execute('update notes set value = ?', ('changed',))
            with closing(sqlite3.connect(dest)) as db:
                self.assertEqual(db.execute('select value from notes').fetchone(), ('original',))
            self.assertEqual(dest.stat().st_mode & 0o777, 0o600)

    def test_atomic_link_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'old').mkdir(); (root / 'new').mkdir()
            link = root / 'active'; link.symlink_to(root / 'old')
            updater.replace_link(link, root / 'new')
            self.assertEqual(link.resolve(), root / 'new')
            self.assertTrue((root / 'old').is_dir())

    def test_health_rejects_external_url(self):
        with self.assertRaises(ValueError):
            updater.health('https://example.com/', '', 1)

    def test_schema_changes_are_held_before_activation(self):
        with patch.object(updater, 'git_output', return_value=b'cps/config_sql.py'):
            with self.assertRaisesRegex(RuntimeError, 'migration code changed'):
                updater.reject_schema_changes('reader', Path('/tmp'), 'old', 'new')

    def test_failed_health_restores_previous_release(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old = root / 'old'; old.mkdir(); (old / '.venv/bin').mkdir(parents=True)
            active = root / 'active'; active.symlink_to(old)
            db = root / 'app.db'
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.execute('create table settings (id integer)')
            args = SimpleNamespace(active=str(active), releases=str(root / 'releases'),
                backups=str(root / 'backups'), user='reader', branch='main', repo='example',
                adopt_baseline=None, stage_only=False, reviewed_schema_revision=None, optional_database=[], uv='/bin/true', service='library.service',
                database=[str(db)], health_url='http://127.0.0.1:8083/', health_text='library', health_timeout=1)
            commands = []
            def fake_user(user, *items, **kwargs):
                if items[:2] == ('git', 'clone'):
                    stage = Path(items[-1]); (stage / '.venv/bin').mkdir(parents=True)
            def fake_git(user, directory, *items):
                if items[:2] == ('rev-parse', 'HEAD'):
                    return b'old' if Path(directory) == old else b'new'
                return b''
            def fake_run(items, **kwargs):
                commands.append(list(items))
            with patch.object(updater.pwd, 'getpwnam', return_value=SimpleNamespace(pw_uid=0, pw_gid=0)), \
                 patch.object(updater.os, 'chown'), patch.object(updater, 'as_user', side_effect=fake_user), \
                 patch.object(updater, 'git_output', side_effect=fake_git), \
                 patch.object(updater, 'output', return_value=b'requests==1.0'), \
                 patch.object(updater, 'run', side_effect=fake_run), \
                 patch.object(updater, 'health', side_effect=RuntimeError('offline')):
                with self.assertRaisesRegex(RuntimeError, 'offline'):
                    updater.update(args)
            self.assertEqual(active.resolve(), old)
            self.assertEqual(commands.count(['systemctl', 'start', 'library.service']), 2)
            self.assertEqual(len(list((root / 'backups').glob('*/0-app.db'))), 1)


if __name__ == '__main__':
    unittest.main()
