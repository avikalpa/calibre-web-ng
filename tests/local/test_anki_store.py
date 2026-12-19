import base64
import hashlib
import importlib.util
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('anki_store', Path(__file__).resolve().parents[2] / 'cps/anki_store.py')
storemod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(storemod)


def unb64(s):
    return base64.b64decode(s + '=' * (-len(s) % 4))


class AnkiStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = storemod.Store(Path(self.tmp.name) / 'anki')

    def test_hash_is_a_phc_pbkdf2_string_that_verifies(self):
        h = storemod.phc_hash('correct horse')
        _, alg, params, salt, digest = h.split('$')
        self.assertEqual(alg, 'pbkdf2-sha256')
        self.assertEqual(params, 'i={},l=32'.format(storemod.PBKDF2_ROUNDS))
        self.assertNotIn('=', salt + digest)          # PHC base64 has no padding
        again = hashlib.pbkdf2_hmac('sha256', b'correct horse', unb64(salt), storemod.PBKDF2_ROUNDS, 32)
        self.assertEqual(again, unb64(digest))
        self.assertNotEqual(h, storemod.phc_hash('correct horse'))   # fresh salt each time

    def test_library_login_enables_and_a_new_password_replaces_the_secret(self):
        row, changed = self.store.enable(3, 'Reader One', storemod.login_fingerprint('hash-1'))
        self.assertTrue(changed)
        self.assertEqual(self.store.server_users(), [(row['name'], row['pw_hash'])])
        again, changed = self.store.enable(3, 'Reader One', storemod.login_fingerprint('hash-1'))
        self.assertFalse(changed)
        self.assertEqual(self.store.host_key(again), self.store.host_key(row))
        moved, changed = self.store.enable(3, 'Reader One', storemod.login_fingerprint('hash-2'))
        self.assertTrue(changed)
        self.assertNotEqual(self.store.host_key(moved), self.store.host_key(row))
        self.store.clear_password(3)
        self.assertEqual(self.store.server_users(), [])

    def test_fingerprint_hides_the_password_hash(self):
        fp = storemod.login_fingerprint('scrypt:32768:8:1$salt$abcdef')
        self.assertEqual(len(fp), 16)
        self.assertNotIn('abcdef', fp)

    def test_sync_names_are_folder_safe_and_unique(self):
        a = self.store.ensure(1, 'Ana María')['name']
        b = self.store.ensure(2, 'ana maría')['name']
        c = self.store.ensure(3, '../..')['name']
        self.assertEqual(a, 'ana-mar-a')
        self.assertNotEqual(a, b)
        self.assertTrue(all(ch.isalnum() or ch in '._-' for ch in c) and not c.startswith('.'))

    def test_files_are_private(self):
        self.store.enable(1, 'x', 'fp')
        self.assertEqual(os.stat(Path(self.tmp.name) / 'anki').st_mode & 0o777, 0o700)
        self.assertEqual(os.stat(Path(self.tmp.name) / 'anki/anki.sqlite3').st_mode & 0o777, 0o600)

    def test_ankiweb_key_replaces_and_clears(self):
        self.store.set_ankiweb(5, 'u', 'me@example.com', 'k1', None)
        self.store.set_ankiweb_endpoint(5, 'https://sync9.example/')
        row = self.store.get(5)
        self.assertEqual((row['ankiweb_hkey'], row['ankiweb_endpoint']), ('k1', 'https://sync9.example/'))
        self.store.clear_ankiweb(5)
        self.assertIsNone(self.store.get(5)['ankiweb_hkey'])


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


@unittest.skipUnless(importlib.util.find_spec('anki'), 'the anki package is not installed')
class AnkiServerAcceptsOurHashes(unittest.TestCase):
    """Anki's own sync server, started the way anki_sync.py starts it, accepts
    the key host_key() hands out for a user it only knows by a hashed secret,
    and refuses a made-up one."""

    def test_sign_in(self):
        from anki.collection import Collection
        with tempfile.TemporaryDirectory() as tmp:
            store = storemod.Store(Path(tmp) / 'anki')
            row, _ = store.enable(1, 'reader', 'fp')
            (name, pw_hash), = store.server_users()
            port = free_port()
            env = dict(os.environ, SYNC_BASE=str(Path(tmp) / 'server'), SYNC_HOST='127.0.0.1',
                       SYNC_PORT=str(port), PASSWORDS_HASHED='1', SYNC_USER1='{}:{}'.format(name, pw_hash))
            server = subprocess.Popen([sys.executable, '-m', 'anki.syncserver'], env=env,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                for _ in range(100):
                    try:
                        socket.create_connection(('127.0.0.1', port), 0.2).close()
                        break
                    except OSError:
                        time.sleep(0.1)
                col = Collection(str(Path(tmp) / 'client.anki2'))
                try:
                    endpoint = 'http://127.0.0.1:{}/'.format(port)
                    from anki.sync import SyncAuth
                    status = col.sync_collection(SyncAuth(hkey=store.host_key(row), endpoint=endpoint), False)
                    self.assertIsNotNone(status)
                    with self.assertRaises(Exception):
                        col.sync_collection(SyncAuth(hkey='0' * 40, endpoint=endpoint), False)
                finally:
                    col.close()
            finally:
                server.terminate()
                server.wait()


if __name__ == '__main__':
    unittest.main()
