import importlib.util, os, pathlib, sys, tempfile, types, unittest
from unittest.mock import MagicMock, patch
import requests

ROOT = pathlib.Path(__file__).resolve().parents[2]


def load():
    """The Google provider on its own, with the application around it stubbed out."""
    warnings = []
    cps = types.ModuleType('cps')
    cps.config = types.SimpleNamespace(config_googlebooks_api_key='')
    cps.logger = types.SimpleNamespace(create=lambda: types.SimpleNamespace(
        warning=lambda *a: warnings.append(' '.join(map(str, a))), error=lambda *a: warnings.append(a[0] % a[1:])))
    iso = types.ModuleType('cps.isoLanguages'); iso.get_lang3 = iso.get_language_name = lambda *a: ''
    cps.isoLanguages = iso
    meta = types.ModuleType('cps.services.Metadata')
    meta.Metadata = type('Metadata', (), {'active': True, 'get_title_tokens': staticmethod(lambda q, **k: q.split())})
    meta.MetaRecord = meta.MetaSourceInfo = MagicMock
    mods = {'cps': cps, 'cps.isoLanguages': iso, 'cps.services': types.ModuleType('cps.services'),
            'cps.services.Metadata': meta}
    spec = importlib.util.spec_from_file_location('gb', ROOT / 'cps/metadata_provider/google.py')
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, mods):
        spec.loader.exec_module(module)
    return module, cps.config, warnings


class GoogleBooksKey(unittest.TestCase):
    def setUp(self):
        self.gb, self.config, self.warnings = load()
        clean = {k: v for k, v in os.environ.items() if not k.startswith('GOOGLE_BOOKS')}
        env = patch.dict(os.environ, clean, clear=True); env.start(); self.addCleanup(env.stop)

    def test_admin_page_then_environment_then_file(self):
        self.assertEqual(self.gb.api_key(), '')
        with tempfile.NamedTemporaryFile('w', suffix='.key') as f:
            f.write('from-file\n'); f.flush()
            os.environ['GOOGLE_BOOKS_API_KEY_FILE'] = f.name
            self.assertEqual(self.gb.api_key(), 'from-file')
            os.environ['GOOGLE_BOOKS_API_KEY'] = 'from-env'
            self.assertEqual(self.gb.api_key(), 'from-env')
            self.config.config_googlebooks_api_key = 'from-page'
            self.assertEqual(self.gb.api_key(), 'from-page')

    def test_unreadable_file_is_no_key(self):
        os.environ['GOOGLE_BOOKS_API_KEY_FILE'] = '/nonexistent/key'
        self.assertEqual(self.gb.api_key(), '')
        self.assertTrue(self.warnings)

    def test_unset_admin_value_is_no_key(self):
        self.config.config_googlebooks_api_key = None
        self.assertEqual(self.gb.api_key(), '')

    def test_key_goes_in_a_header_and_never_in_the_log(self):
        os.environ['GOOGLE_BOOKS_API_KEY'] = 'sekrit'
        seen = {}

        def get(session, url, **kw):
            seen.update(url=url, headers=kw['headers'])
            response = requests.Response(); response.status_code = 403; response.url = url
            return response
        with patch.object(requests.Session, 'get', get):
            self.assertIsNone(self.gb.Google().search('some book'))
        self.assertEqual(seen['headers'], {'X-Goog-Api-Key': 'sekrit'})
        self.assertNotIn('sekrit', seen['url'] + ' '.join(self.warnings))
        self.assertTrue(self.warnings)

    def test_hint_only_without_a_key(self):
        self.assertIn('API key', self.gb.Google.failure_hint())
        os.environ['GOOGLE_BOOKS_API_KEY'] = 'k'
        self.assertEqual(self.gb.Google.failure_hint(), '')


if __name__ == '__main__':
    unittest.main()
