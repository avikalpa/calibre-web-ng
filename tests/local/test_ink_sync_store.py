import concurrent.futures
import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('ink_sync_store', Path(__file__).resolve().parents[2] / 'cps/ink_sync_store.py')
storemod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(storemod)


class InkStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = storemod.Store(Path(self.tmp.name) / 'sync.db')

    def test_tokens_isolate_users_and_can_be_revoked(self):
        first = self.store.add_token(7, 'reader')
        second = self.store.add_token(8, 'other')
        self.assertEqual(self.store.authenticate(first), 7)
        self.assertEqual(self.store.authenticate(second), 8)
        self.store.revoke_token(first)
        self.assertIsNone(self.store.authenticate(first))
        self.assertEqual(self.store.authenticate(second), 8)

    def test_revision_conflict_history_and_delete(self):
        a = self.store.put(7, 'Book/ink.lua', b'first', None)
        b = self.store.put(7, 'Book/ink.lua', b'second', a['rev'])
        with self.assertRaises(storemod.Conflict):
            self.store.put(7, 'Book/ink.lua', b'lost', a['rev'])
        self.assertEqual(self.store.download(7, 'book/ink.lua')[0], b'second')
        self.assertEqual(self.store.download(7, 'Book/ink.lua', a['rev'])[0], b'first')
        self.assertEqual(len(self.store.history(7, 'Book/ink.lua')), 2)
        with self.assertRaises(storemod.Conflict):
            self.store.delete(7, 'Book/ink.lua', a['rev'])
        self.store.delete(7, 'Book/ink.lua', b['rev'])
        self.assertEqual(self.store.listing(7)['entries'], [])
        self.assertEqual(self.store.download(7, 'Book/ink.lua', a['rev'])[0], b'first')
        self.store.restore(7, 'Book/ink.lua', a['rev'])
        self.assertEqual(self.store.download(7, 'Book/ink.lua')[0], b'first')
        with self.assertRaises(storemod.NotFound):
            self.store.download(8, 'Book/ink.lua')

    def test_concurrent_writers_cannot_overwrite_each_other(self):
        rev = self.store.put(1, 'book', b'initial', None)['rev']
        def update(value):
            try:
                self.store.put(1, 'book', value, rev)
                return 'ok'
            except storemod.Conflict:
                return 'conflict'
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(update, [b'one', b'two']))
        self.assertEqual(sorted(result), ['conflict', 'ok'])
        self.assertEqual(len(self.store.history(1, 'book')), 2)

    def test_listing_is_paginated_without_crossing_users(self):
        for index in range(205):
            self.store.put(1, 'book/%03d' % index, b'x', None)
        self.store.put(2, 'book/other', b'x', None)
        first = self.store.listing(1)
        second = self.store.listing(1, first['next'], first['generation'])
        self.assertEqual(len(first['entries']), 200)
        self.assertEqual(len(second['entries']), 5)
        self.assertIsNone(second['next'])
        self.store.put(1, 'later', b'x', None)
        with self.assertRaises(storemod.Conflict):
            self.store.listing(1, first['next'], first['generation'])
        self.assertEqual(len({x['rel'] for x in first['entries'] + second['entries']}), 205)

    def test_rejects_unsafe_paths(self):
        for path in ('../escape', '/absolute', 'a/../b', 'a//b', 'a\\b', 'a/', '', 'bad\nname'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.store.put(1, path, b'x', None)


if __name__ == '__main__':
    unittest.main()
