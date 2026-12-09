from pathlib import Path
import importlib.util
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('ink_sync_store', Path(__file__).resolve().parents[2] / 'cps/ink_sync_store.py')
storemod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(storemod)
DAY = storemod.DAY


class RetentionTests(unittest.TestCase):
    def make(self, **policy):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        store = storemod.Store(Path(tmp.name) / 'sync.db', storemod.Policy(**policy))
        store.now = 1_000_000_000
        store.clock = lambda: store.now
        return store

    def write(self, store, path, data, user=1):
        rows = store.listing(user)['entries']
        current = next((e['rev'] for e in rows if e['rel'].lower() == path.lower()), None)
        return store.put(user, path, data, current)

    def test_current_version_is_kept_and_history_is_bounded_by_count(self):
        store = self.make(keep_revisions=4, min_keep=2, keep_days=3650)
        for index in range(20):
            self.write(store, 'book/ink', b'v%d' % index)
            store.now += 60
        history = store.history(1, 'book/ink')
        self.assertEqual(len(history), 1 + 4)           # current plus four older
        self.assertTrue(history[0]['current'])
        self.assertEqual(store.download(1, 'book/ink')[0], b'v19')

    def test_old_revisions_expire_but_the_newest_few_always_stay(self):
        store = self.make(keep_revisions=10, min_keep=2, keep_days=30)
        for index in range(6):
            self.write(store, 'n', b'v%d' % index)
            store.now += 60
        store.now += 40 * DAY                           # everything is now older than keep_days
        self.write(store, 'n', b'latest')
        history = store.history(1, 'n')
        self.assertEqual(len(history), 1 + 2)           # current plus min_keep, however old

    def test_history_of_one_file_is_capped_by_bytes(self):
        store = self.make(keep_revisions=50, min_keep=1, keep_days=3650, path_history_bytes=2500)
        for index in range(10):
            self.write(store, 'big', bytes([index]) * 1000)
            store.now += 60
        older = [r for r in store.history(1, 'big') if not r['current']]
        self.assertLessEqual(sum(r['size'] for r in older), 2500)
        self.assertGreaterEqual(len(older), 1)          # the newest older revision always survives

    def test_current_revision_is_never_pruned_and_restore_still_works(self):
        store = self.make(keep_revisions=1, min_keep=1)
        first = self.write(store, 'f', b'one')
        for value in (b'two', b'three', b'four'):
            self.write(store, 'f', value)
        self.assertEqual(store.download(1, 'f')[0], b'four')
        with self.assertRaises(storemod.NotFound):
            store.download(1, 'f', first['rev'])        # pruned away
        previous = [r for r in store.history(1, 'f') if not r['current']][0]
        store.restore(1, 'f', previous['rev'])
        self.assertEqual(store.download(1, 'f')[0], b'three')

    def test_deletion_records_expire_completely(self):
        store = self.make(tombstone_days=90)
        meta = self.write(store, 'gone', b'data')
        store.delete(1, 'gone', meta['rev'])
        store.now += 91 * DAY
        self.assertEqual(store.prune(), 2)              # the file's revision and its deletion record
        self.assertEqual(store.usage()[0]['revisions'] if store.usage() else 0, 0)
        # a reader returning after that long uploads it as a new file
        store.put(1, 'gone', b'again', None)

    def test_a_full_quota_is_relieved_by_pruning_not_by_refusing(self):
        store = self.make(user_bytes=20_000, keep_revisions=50, min_keep=1, keep_days=3650)
        for index in range(30):                         # history alone would exceed the limit
            self.write(store, 'busy', bytes([index]) * 1000)
            store.now += 60
        self.assertEqual(store.download(1, 'busy')[0][:1], bytes([29]))
        self.assertLessEqual(store.usage()[0]['stored_bytes'], 20_000)

    def test_quota_still_refuses_when_live_files_alone_do_not_fit(self):
        store = self.make(user_bytes=5000)
        self.write(store, 'a', b'x' * 1000)
        with self.assertRaises(storemod.QuotaExceeded):
            self.write(store, 'b', b'y' * 2000)         # 2 x 2000 bytes stored twice > room left
        self.assertEqual(store.download(1, 'a')[0], b'x' * 1000)   # existing data untouched

    def test_users_are_pruned_and_counted_independently(self):
        store = self.make(keep_revisions=1, min_keep=1)
        for index in range(4):
            self.write(store, 'f', b'a%d' % index, user=1)
            self.write(store, 'f', b'b%d' % index, user=2)
        report = {r['user_id']: r for r in store.usage()}
        self.assertEqual(report[1]['revisions'], report[2]['revisions'])
        self.assertEqual(store.download(1, 'f')[0], b'a3')
        self.assertEqual(store.download(2, 'f')[0], b'b3')

    def test_environment_settings_are_validated(self):
        import os
        os.environ['INK_SYNC_KEEP_REVISIONS'] = 'not-a-number'
        os.environ['INK_SYNC_QUOTA_MB'] = '-5'
        try:
            policy = storemod.Policy()
            self.assertEqual(policy.keep_revisions, 10)
            self.assertEqual(policy.user_bytes, 2048 * storemod.MIB)
        finally:
            del os.environ['INK_SYNC_KEEP_REVISIONS'], os.environ['INK_SYNC_QUOTA_MB']


if __name__ == '__main__':
    unittest.main()
