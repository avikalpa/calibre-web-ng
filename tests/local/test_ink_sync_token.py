from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

script = Path(__file__).resolve().parents[2] / 'scripts/ink-sync-token.py'


class TokenTests(unittest.TestCase):
    def test_create_is_private_and_rejects_guest_and_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); app = root / 'app.db'; sync = root / 'sync.db'; out = root / 'token'
            db = sqlite3.connect(app)
            db.execute('create table user (id integer, name text, role integer)')
            db.executemany('insert into user values (?,?,?)', [(1, 'reader', 0), (2, 'guest', 32)])
            db.commit(); db.close()
            base = [sys.executable, str(script), '--app-db', str(app), '--sync-db', str(sync)]
            good = subprocess.run(base + ['create', '--user', 'reader', '--label', 'tablet', '--output', str(out)], capture_output=True)
            self.assertEqual(good.returncode, 0, good.stderr.decode())
            token = out.read_text().strip()
            self.assertGreaterEqual(len(token), 32)
            self.assertNotIn(token.encode(), good.stdout)
            self.assertEqual(out.stat().st_mode & 0o777, 0o600)
            self.assertNotEqual(subprocess.run(base + ['create', '--user', 'reader', '--label', 'other', '--output', str(out)], capture_output=True).returncode, 0)
            self.assertEqual(out.read_text().strip(), token)
            guest = root / 'guest-token'
            self.assertNotEqual(subprocess.run(base + ['create', '--user', 'guest', '--label', 'bad', '--output', str(guest)], capture_output=True).returncode, 0)
            self.assertFalse(guest.exists())
            self.assertEqual(subprocess.run(base + ['revoke', '--token-file', str(out)], capture_output=True).returncode, 0)


if __name__ == '__main__':
    unittest.main()
