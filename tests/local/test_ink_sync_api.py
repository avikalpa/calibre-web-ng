import importlib.util
from pathlib import Path
import sys
import tempfile
import types
import unittest

try:
    from flask import Flask
except ImportError:
    Flask = None

root = Path(__file__).resolve().parents[2]


@unittest.skipUnless(Flask, 'Flask is needed for API integration tests')
class InkSyncApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        package = types.ModuleType('ink_test_package')
        package.__path__ = [str(root / 'cps')]
        sys.modules[package.__name__] = package
        fake_ub = types.ModuleType('ink_test_package.ub')
        class Field:
            def __eq__(self, other): return other
        class User:
            id = Field()
        class Query:
            def filter(self, ident): self.ident = ident; return self
            def one_or_none(self):
                if self.ident == 3: return types.SimpleNamespace(id=3, name='Reader', is_anonymous=False, is_active=True)
                if self.ident == 4: return types.SimpleNamespace(id=4, name='Other', is_anonymous=False, is_active=True)
                if self.ident == 5: return types.SimpleNamespace(id=5, name='Guest', is_anonymous=True, is_active=True)
                return None
        fake_ub.User = User
        fake_ub.session = types.SimpleNamespace(query=lambda cls: Query())
        fake_ub.app_DB_path = None
        sys.modules[fake_ub.__name__] = fake_ub
        package.ub = fake_ub
        for name in ('ink_sync_store', 'ink_sync'):
            spec = importlib.util.spec_from_file_location('ink_test_package.' + name, root / 'cps' / (name + '.py'))
            mod = importlib.util.module_from_spec(spec); sys.modules[spec.name] = mod; spec.loader.exec_module(mod)
        cls.api = sys.modules['ink_test_package.ink_sync']
        cls.storemod = sys.modules['ink_test_package.ink_sync_store']

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.db = self.storemod.Store(Path(self.tmp.name) / 'ink.db')
        self.token = self.db.add_token(3, 'first')
        self.other = self.db.add_token(4, 'other')
        self.guest = self.db.add_token(5, 'guest')
        self.api.store = lambda: self.db
        app = Flask(__name__); app.register_blueprint(self.api.ink_sync)
        self.client = app.test_client()

    def request(self, method, endpoint, token=None, **kwargs):
        headers = kwargs.pop('headers', {})
        if '?' in endpoint:
            from urllib.parse import parse_qs
            endpoint, query = endpoint.split('?', 1)
            values = parse_qs(query)
            if 'path' in values:
                from urllib.parse import quote
                headers['X-Ink-Path'] = quote(values['path'][0], safe='')
            if 'revision' in values: headers['X-Ink-Revision'] = values['revision'][0]
        if token: headers['Authorization'] = 'Bearer ' + token
        return self.client.open('/api/ink-sync/v1/' + endpoint, method=method, headers=headers, **kwargs)

    def test_library_login_hands_out_a_token_and_replaces_the_device_token(self):
        reader = types.SimpleNamespace(id=3, name='Reader', is_active=True)
        self.api.check_login = lambda u, p: reader if (u, p) == ('reader', 'library-pw') else None
        post = lambda body: self.client.post('/api/ink-sync/v1/login', json=body)
        self.assertEqual(post({'username': 'reader', 'password': 'nope'}).status_code, 401)
        self.assertEqual(post({'username': 'reader'}).status_code, 400)
        first = post({'username': 'reader', 'password': 'library-pw', 'label': 'kobo'}).get_json()['token']
        self.assertEqual(self.request('GET', 'account', first).get_json()['name'], 'Reader')
        second = post({'username': 'reader', 'password': 'library-pw', 'label': 'kobo'}).get_json()['token']
        self.assertEqual(self.request('GET', 'files', first).status_code, 401)
        self.assertEqual(self.request('GET', 'files', second).status_code, 200)
        self.assertEqual(self.request('GET', 'files', self.token).status_code, 200)   # (other devices stay)

    def test_authentication_and_user_isolation(self):
        self.assertEqual(self.request('GET', 'files').status_code, 401)
        self.assertEqual(self.request('GET', 'files', self.guest).status_code, 401)
        self.assertEqual(self.request('GET', 'files', 'bogus').status_code, 401)
        self.assertEqual(self.request('PUT', 'file?path=test', self.token, data=b'ink').status_code, 200)
        self.assertEqual(self.request('GET', 'file?path=test', self.other).status_code, 404)
        result = self.request('GET', 'file?path=test', self.token)
        self.assertEqual(result.data, b'ink')
        self.assertEqual(result.headers['Cache-Control'], 'no-store')
        self.db.revoke_token(self.token)
        self.assertEqual(self.request('GET', 'files', self.token).status_code, 401)

    def test_conflict_and_recovery(self):
        initial = self.request('PUT', 'file?path=book%2Fink', self.token, data=b'one').json
        changed = self.request('PUT', 'file?path=book%2Fink', self.token, data=b'two',
                               headers={'X-Ink-Expected': initial['rev']}).json
        stale = self.request('PUT', 'file?path=book%2Fink', self.token, data=b'bad',
                             headers={'X-Ink-Expected': initial['rev']})
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(self.request('GET', 'file?path=book%2Fink', self.token).data, b'two')
        self.assertEqual(self.request('DELETE', 'file?path=book%2Fink', self.token,
                                      headers={'X-Ink-Expected': changed['rev']}).status_code, 204)
        restored = self.request('POST', 'restore?path=book%2Fink&revision=' + initial['rev'], self.token)
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(self.request('GET', 'file?path=book%2Fink', self.token).data, b'one')
        self.assertEqual(self.request('PUT', 'file?path=..%2Fbad', self.token, data=b'x').status_code, 400)


if __name__ == '__main__':
    unittest.main()
