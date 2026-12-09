"""Private, revisioned storage for Ink Away files.

The sync database is separate from calibre's metadata.db and Calibre-Web's
app.db. Data is opaque to the server: clients own the Ink Away format.
"""
import hashlib
from contextlib import closing
import os
from pathlib import Path, PurePosixPath
import secrets
import sqlite3
import time



def _setting(name, default, minimum=1):
    """A positive integer from the environment, or the default if unset or invalid."""
    try:
        value = int(os.environ.get(name, ''))
    except ValueError:
        return default
    return value if value >= minimum else default


MIB = 1024 * 1024
DAY = 86400
MAX_FILE = _setting('INK_SYNC_MAX_FILE_MB', 64) * MIB


class Policy:
    """What the server keeps. Current versions are always kept; history is bounded.

    - keep_revisions: older revisions kept per file, newest first.
    - keep_days: older revisions past the newest `min_keep` are dropped after this age.
    - min_keep: this many of the newest older revisions are kept regardless of age.
    - path_history_bytes: cap on the bytes of older revisions of one file.
    - tombstone_days: a deleted file's record and history are removed after this long.
    - user_bytes: everything stored for one user, current files included.
    - max_rows: a sanity bound on stored revisions per user.
    """

    def __init__(self, keep_revisions=None, keep_days=None, min_keep=None, path_history_bytes=None,
                 tombstone_days=None, user_bytes=None, max_rows=None):
        self.keep_revisions = keep_revisions or _setting('INK_SYNC_KEEP_REVISIONS', 10)
        self.keep_days = keep_days or _setting('INK_SYNC_KEEP_DAYS', 30)
        self.min_keep = min_keep if min_keep is not None else _setting('INK_SYNC_MIN_KEEP', 3, 0)
        self.path_history_bytes = path_history_bytes or _setting('INK_SYNC_PATH_HISTORY_MB', 256) * MIB
        self.tombstone_days = tombstone_days or _setting('INK_SYNC_TOMBSTONE_DAYS', 90)
        self.user_bytes = user_bytes or _setting('INK_SYNC_QUOTA_MB', 2048) * MIB
        self.max_rows = max_rows or _setting('INK_SYNC_MAX_ROWS', 200000)


MAX_USER_BYTES = Policy().user_bytes


class Conflict(Exception):
    pass


class NotFound(Exception):
    pass


class QuotaExceeded(Exception):
    pass


def validate_path(value):
    if not isinstance(value, str) or not value or len(value.encode('utf-8')) > 400:
        raise ValueError('invalid path')
    if '\\' in value or any(ord(c) < 32 or ord(c) == 127 for c in value) or value.startswith('/') or value.endswith('/'):
        raise ValueError('invalid path')
    if any(part in ('', '.', '..') for part in value.split('/')):
        raise ValueError('invalid path')
    if PurePosixPath(value).as_posix() != value:
        raise ValueError('invalid path')
    return value


class Store:
    def __init__(self, path, policy=None):
        self.policy = policy or Policy()
        self.clock = time.time
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.path.is_symlink():
            raise ValueError('database path cannot be a symlink')
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
        except FileExistsError:
            pass
        with closing(self.connect()) as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS ink_tokens (
                    token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL,
                    created INTEGER NOT NULL, label TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS ink_generation (
                    user_id INTEGER PRIMARY KEY, revision INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS ink_files (
                    user_id INTEGER NOT NULL, path TEXT NOT NULL COLLATE NOCASE,
                    revision TEXT NOT NULL, digest TEXT NOT NULL,
                    data BLOB, updated INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (user_id, path)
                );
                CREATE TABLE IF NOT EXISTS ink_history (
                    user_id INTEGER NOT NULL, path TEXT NOT NULL COLLATE NOCASE,
                    revision TEXT NOT NULL, digest TEXT NOT NULL,
                    data BLOB, updated INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (user_id, path, revision)
                );
            ''')
        os.chmod(self.path, 0o600)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        return db

    def add_token(self, user_id, label):
        token = secrets.token_urlsafe(32)
        with closing(self.connect()) as db:
            db.execute('INSERT INTO ink_tokens VALUES (?, ?, ?, ?)',
                       (hashlib.sha256(token.encode()).hexdigest(), int(user_id), int(time.time()), label[:100]))
        return token

    def authenticate(self, token):
        if not isinstance(token, str) or len(token) < 32 or len(token) > 256:
            return None
        with closing(self.connect()) as db:
            row = db.execute('SELECT user_id FROM ink_tokens WHERE token_hash=?',
                             (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
        return row['user_id'] if row else None

    def revoke_token(self, token):
        with closing(self.connect()) as db:
            db.execute('DELETE FROM ink_tokens WHERE token_hash=?', (hashlib.sha256(token.encode()).hexdigest(),))

    def list_tokens(self):
        """Token metadata only: an identifier prefix, owner id, label and creation time."""
        with closing(self.connect()) as db:
            rows = db.execute('SELECT token_hash, user_id, label, created FROM ink_tokens ORDER BY created, rowid').fetchall()
        return [{'id': row['token_hash'][:12], 'user_id': row['user_id'], 'label': row['label'],
                 'created': row['created']} for row in rows]

    def revoke_label(self, label, user_id=None):
        """Revoke every token with this exact label, optionally for one user. Returns the count."""
        with closing(self.connect()) as db:
            if user_id is None:
                cursor = db.execute('DELETE FROM ink_tokens WHERE label=?', (label[:100],))
            else:
                cursor = db.execute('DELETE FROM ink_tokens WHERE label=? AND user_id=?', (label[:100], int(user_id)))
            return cursor.rowcount

    @staticmethod
    def _metadata(row):
        return {'rel': row['path'], 'rev': row['revision'], 'size': row['size'],
                'hash': row['digest'], 'mtime': row['updated']}

    def listing(self, user_id, after=None, generation=None, limit=200):
        if after is not None:
            validate_path(after)
        db = self.connect()
        try:
            db.execute('BEGIN')
            row = db.execute('SELECT revision FROM ink_generation WHERE user_id=?', (user_id,)).fetchone()
            current = row['revision'] if row else 0
            if generation is not None and generation != str(current):
                raise Conflict()
            rows = db.execute('SELECT path,revision,digest,updated,length(data) AS size FROM ink_files '
                              'WHERE user_id=? AND deleted=0 AND path > ? COLLATE NOCASE '
                              'ORDER BY path COLLATE NOCASE LIMIT ?', (user_id, after or '', limit + 1)).fetchall()
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()
        more = len(rows) > limit
        rows = rows[:limit]
        return {'entries': [self._metadata(row) for row in rows], 'next': rows[-1]['path'] if more else None,
                'generation': str(current)}

    def download(self, user_id, path, revision=None):
        path = validate_path(path)
        with closing(self.connect()) as db:
            if revision:
                row = db.execute('SELECT *,length(data) AS size FROM ink_history WHERE user_id=? AND path=? AND revision=?',
                                 (user_id, path, revision)).fetchone()
            else:
                row = db.execute('SELECT *,length(data) AS size FROM ink_files WHERE user_id=? AND path=?', (user_id, path)).fetchone()
        if not row or row['deleted']:
            raise NotFound()
        return bytes(row['data']), self._metadata(row)

    def put(self, user_id, path, data, expected):
        path = validate_path(path)
        if not isinstance(data, bytes) or len(data) > MAX_FILE:
            raise QuotaExceeded()
        db = self.connect()
        try:
            db.execute('BEGIN IMMEDIATE')
            now = int(self.clock())
            row = db.execute('SELECT revision, deleted, length(data) AS size FROM ink_files WHERE user_id=? AND path=?',
                             (user_id, path)).fetchone()
            current = row['revision'] if row and not row['deleted'] else None
            if current != expected:
                raise Conflict()
            self._prune_path(db, user_id, path, now)
            replaced = (row['size'] or 0) if row else 0
            # the new bytes are stored twice (current file and its history row)
            needed = 2 * len(data) - replaced
            if self._stored(db, user_id) + needed > self.policy.user_bytes or self._rows(db, user_id) >= self.policy.max_rows:
                self._sweep(db, user_id, now, aggressive=True)
                if self._stored(db, user_id) + needed > self.policy.user_bytes or self._rows(db, user_id) >= self.policy.max_rows:
                    raise QuotaExceeded()
            revision, digest = secrets.token_hex(16), hashlib.sha256(data).hexdigest()
            values = (user_id, path, revision, digest, data, now, 0)
            db.execute('INSERT INTO ink_history VALUES (?,?,?,?,?,?,?)', values)
            db.execute('INSERT OR REPLACE INTO ink_files VALUES (?,?,?,?,?,?,?)', values)
            db.execute('INSERT INTO ink_generation VALUES (?,1) ON CONFLICT(user_id) DO UPDATE SET revision=revision+1', (user_id,))
            self._prune_path(db, user_id, path, now)
            db.commit()
            return {'rel': path, 'rev': revision, 'size': len(data), 'hash': digest, 'mtime': now}
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _stored(db, user_id):
        """Bytes held for a user: every retained revision plus the current-file copies."""
        history = db.execute('SELECT COALESCE(SUM(length(data)),0) FROM ink_history WHERE user_id=?', (user_id,)).fetchone()[0]
        live = db.execute('SELECT COALESCE(SUM(length(data)),0) FROM ink_files WHERE user_id=?', (user_id,)).fetchone()[0]
        return history + live

    @staticmethod
    def _rows(db, user_id):
        return db.execute('SELECT COUNT(*) FROM ink_history WHERE user_id=?', (user_id,)).fetchone()[0]

    def _prune_path(self, db, user_id, path, now, aggressive=False):
        """Drop old revisions of one file by policy. The current revision is never dropped."""
        policy = self.policy
        file_row = db.execute('SELECT revision FROM ink_files WHERE user_id=? AND path=?', (user_id, path)).fetchone()
        current = file_row['revision'] if file_row else None
        older = [r for r in db.execute(
            'SELECT rowid AS id, revision, updated, COALESCE(length(data),0) AS size FROM ink_history '
            'WHERE user_id=? AND path=? ORDER BY rowid DESC', (user_id, path)) if r['revision'] != current]
        keep_n = 1 if aggressive else policy.min_keep
        limit = keep_n if aggressive else policy.keep_revisions
        cutoff = now - policy.keep_days * DAY
        kept, used = [], 0
        for index, r in enumerate(older):
            protected = index < keep_n
            fresh = index < limit and r['updated'] >= cutoff
            if not (protected or fresh):
                continue
            if kept and used + r['size'] > policy.path_history_bytes:
                continue
            kept.append(r['id'])
            used += r['size']
        drop = [r['id'] for r in older if r['id'] not in set(kept)]
        for start in range(0, len(drop), 500):
            chunk = drop[start:start + 500]
            db.execute('DELETE FROM ink_history WHERE rowid IN (%s)' % ','.join('?' * len(chunk)), chunk)
        return len(drop)

    def _sweep(self, db, user_id, now, aggressive=False):
        """Expire old deletion records, then prune every file of one user."""
        cutoff = now - self.policy.tombstone_days * DAY
        for row in db.execute('SELECT path FROM ink_files WHERE user_id=? AND deleted=1 AND updated<?',
                              (user_id, cutoff)).fetchall():
            db.execute('DELETE FROM ink_history WHERE user_id=? AND path=?', (user_id, row['path']))
            db.execute('DELETE FROM ink_files WHERE user_id=? AND path=?', (user_id, row['path']))
        for row in db.execute('SELECT DISTINCT path FROM ink_history WHERE user_id=?', (user_id,)).fetchall():
            self._prune_path(db, user_id, row['path'], now, aggressive)

    def prune(self, user_id=None):
        """Apply the retention policy to one user, or all. Returns the revisions removed."""
        db = self.connect()
        try:
            db.execute('BEGIN IMMEDIATE')
            before = db.execute('SELECT COUNT(*) FROM ink_history').fetchone()[0]
            users = [user_id] if user_id is not None else [r[0] for r in db.execute('SELECT DISTINCT user_id FROM ink_history')]
            for user in users:
                self._sweep(db, user, int(self.clock()))
            after = db.execute('SELECT COUNT(*) FROM ink_history').fetchone()[0]
            db.commit()
            return before - after
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def usage(self):
        """Per-user totals: files, retained revisions and stored bytes against the limit."""
        with closing(self.connect()) as db:
            users = [r[0] for r in db.execute('SELECT user_id FROM ink_files UNION SELECT user_id FROM ink_history ORDER BY 1')]
            report = []
            for user in users:
                files = db.execute('SELECT COUNT(*) FROM ink_files WHERE user_id=? AND deleted=0', (user,)).fetchone()[0]
                report.append({'user_id': user, 'files': files, 'revisions': self._rows(db, user),
                               'stored_bytes': self._stored(db, user), 'limit_bytes': self.policy.user_bytes})
        return report

    def delete(self, user_id, path, expected):
        path = validate_path(path)
        db = self.connect()
        try:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT revision,deleted FROM ink_files WHERE user_id=? AND path=?', (user_id, path)).fetchone()
            if not row or row['deleted']:
                raise NotFound()
            if not expected or expected != row['revision']:
                raise Conflict()
            revision, now = secrets.token_hex(16), int(self.clock())
            values = (user_id, path, revision, '', None, now, 1)
            db.execute('INSERT INTO ink_history VALUES (?,?,?,?,?,?,?)', values)
            db.execute('INSERT OR REPLACE INTO ink_files VALUES (?,?,?,?,?,?,?)', values)
            db.execute('INSERT INTO ink_generation VALUES (?,1) ON CONFLICT(user_id) DO UPDATE SET revision=revision+1', (user_id,))
            self._prune_path(db, user_id, path, now)
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def history(self, user_id, path):
        path = validate_path(path)
        with closing(self.connect()) as db:
            rows = db.execute('SELECT path,revision,digest,updated,length(data) AS size FROM ink_history WHERE user_id=? AND path=? AND deleted=0 ORDER BY rowid DESC',
                              (user_id, path)).fetchall()
            current = db.execute('SELECT revision FROM ink_files WHERE user_id=? AND path=? AND deleted=0',
                                 (user_id, path)).fetchone()
        return [{'rev': row['revision'], 'size': row['size'], 'mtime': row['updated'],
                 'current': bool(current and row['revision'] == current['revision'])} for row in rows]

    def restore(self, user_id, path, revision):
        data, _ = self.download(user_id, path, revision)
        with closing(self.connect()) as db:
            current = db.execute('SELECT revision,deleted FROM ink_files WHERE user_id=? AND path=?',
                                 (user_id, path)).fetchone()
        return self.put(user_id, path, data, current['revision'] if current and not current['deleted'] else None)
