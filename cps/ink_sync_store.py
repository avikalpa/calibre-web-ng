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

MAX_FILE = 64 * 1024 * 1024
MAX_USER_BYTES = 512 * 1024 * 1024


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
    def __init__(self, path):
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
            row = db.execute('SELECT revision, deleted FROM ink_files WHERE user_id=? AND path=?', (user_id, path)).fetchone()
            current = row['revision'] if row and not row['deleted'] else None
            if current != expected:
                raise Conflict()
            used = db.execute('SELECT COALESCE(SUM(length(data)),0) FROM ink_history WHERE user_id=?', (user_id,)).fetchone()[0]
            count = db.execute('SELECT COUNT(*) FROM ink_history WHERE user_id=?', (user_id,)).fetchone()[0]
            if used + len(data) > MAX_USER_BYTES or count >= 10000:
                raise QuotaExceeded()
            revision, digest, now = secrets.token_hex(16), hashlib.sha256(data).hexdigest(), int(time.time())
            values = (user_id, path, revision, digest, data, now, 0)
            db.execute('INSERT INTO ink_history VALUES (?,?,?,?,?,?,?)', values)
            db.execute('INSERT OR REPLACE INTO ink_files VALUES (?,?,?,?,?,?,?)', values)
            db.execute('INSERT INTO ink_generation VALUES (?,1) ON CONFLICT(user_id) DO UPDATE SET revision=revision+1', (user_id,))
            db.commit()
            return {'rel': path, 'rev': revision, 'size': len(data), 'hash': digest, 'mtime': now}
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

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
            revision, now = secrets.token_hex(16), int(time.time())
            values = (user_id, path, revision, '', None, now, 1)
            db.execute('INSERT INTO ink_history VALUES (?,?,?,?,?,?,?)', values)
            db.execute('INSERT OR REPLACE INTO ink_files VALUES (?,?,?,?,?,?,?)', values)
            db.execute('INSERT INTO ink_generation VALUES (?,1) ON CONFLICT(user_id) DO UPDATE SET revision=revision+1', (user_id,))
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
