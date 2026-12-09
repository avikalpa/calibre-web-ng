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

    def test_list_and_revoke_by_label_without_the_token(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); app = root / 'app.db'; sync = root / 'sync.db'
            db = sqlite3.connect(app)
            db.execute('create table user (id integer, name text, role integer)')
            db.execute('insert into user values (1, "reader", 0)')
            db.commit(); db.close()
            base = [sys.executable, str(script), '--sync-db', str(sync)]
            tokens = {}
            for label in ('laptop', 'phone'):
                out = root / label
                self.assertEqual(subprocess.run(base + ['--app-db', str(app), 'create', '--user', 'reader', '--label', label, '--output', str(out)],
                                                capture_output=True).returncode, 0)
                tokens[label] = out.read_text().strip()
            listing = subprocess.run(base + ['list'], capture_output=True, text=True)
            self.assertEqual(listing.returncode, 0)
            self.assertIn('laptop', listing.stdout); self.assertIn('phone', listing.stdout)
            for token in tokens.values():
                self.assertNotIn(token, listing.stdout)
                self.assertNotIn(token[:12], listing.stdout)
            self.assertEqual(subprocess.run(base + ['revoke', '--label', 'phone'], capture_output=True).returncode, 0)
            after = subprocess.run(base + ['list'], capture_output=True, text=True).stdout
            self.assertIn('laptop', after); self.assertNotIn('phone', after)
            self.assertNotEqual(subprocess.run(base + ['revoke', '--label', 'phone'], capture_output=True).returncode, 0)
            self.assertNotEqual(subprocess.run(base + ['--app-db', str(app), 'revoke'], capture_output=True).returncode, 0)

    def test_connect_file_holds_address_then_token_and_rejects_bad_addresses(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); app = root / 'app.db'; sync = root / 'sync.db'; out = root / 'calibre-connect.txt'
            db = sqlite3.connect(app)
            db.execute('create table user (id integer, name text, role integer)')
            db.execute('insert into user values (1, "reader", 0)')
            db.commit(); db.close()
            base = [sys.executable, str(script), '--app-db', str(app), '--sync-db', str(sync)]
            for bad in ('http://library.example', 'https://a b', 'library.example'):
                result = subprocess.run(base + ['create', '--user', 'reader', '--label', 'x', '--output', str(out), '--address', bad],
                                        capture_output=True)
                self.assertNotEqual(result.returncode, 0, bad)
                self.assertFalse(out.exists(), bad)
            good = subprocess.run(base + ['create', '--user', 'reader', '--label', 'kobo', '--output', str(out),
                                          '--address', 'https://library.example'], capture_output=True)
            self.assertEqual(good.returncode, 0, good.stderr.decode())
            lines = out.read_text().split('\n')
            self.assertEqual(lines[0], 'https://library.example')
            self.assertGreaterEqual(len(lines[1]), 32)
            self.assertNotIn(lines[1].encode(), good.stdout)
            self.assertEqual(out.stat().st_mode & 0o777, 0o600)

    def test_usage_and_prune_report_without_touching_current_files(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); sync = root / 'sync.db'
            base = [sys.executable, str(script), '--sync-db', str(sync)]
            usage = subprocess.run(base + ['usage'], capture_output=True, text=True)
            self.assertEqual(usage.returncode, 0, usage.stderr)
            pruned = subprocess.run(base + ['prune'], capture_output=True, text=True)
            self.assertEqual(pruned.returncode, 0, pruned.stderr)
            self.assertIn('Removed 0 revisions', pruned.stdout)


if __name__ == '__main__':
    unittest.main()
