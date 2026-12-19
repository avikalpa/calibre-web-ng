"""Who may sync Anki collections with this library, and where their copies live.

Anki's own sync server does the syncing (see anki_sync.py); this module keeps
what it needs about each library user, apart from Calibre-Web's app.db:

- the name and password hash the sync server checks (the password itself is
  shown once and never stored);
- the AnkiWeb key used to back up the user's AnkiWeb collection (the AnkiWeb
  password is sent to AnkiWeb once and never stored);
- when each copy was last backed up, and how that went.

Everything lives under one folder next to app.db:

    anki/anki.sqlite3                    this store (mode 600)
    anki/server/<name>/                  the sync server's copy of each collection
    anki/mirrors/<user id>/<source>/     a client copy kept in step with AnkiWeb or this server
    anki/backups/<user id>/              dated .colpkg files made from those copies
"""
import base64
import hashlib
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path

SOURCES = ('ankiweb', 'server')
PBKDF2_ROUNDS = 210000


def phc_hash(password, salt=None, rounds=PBKDF2_ROUNDS):
    """A PBKDF2-SHA256 hash in the PHC string format Anki's sync server reads
    when PASSWORDS_HASHED is set ($pbkdf2-sha256$i=...,l=32$salt$hash, base64
    without padding)."""
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, rounds, 32)
    b64 = lambda b: base64.b64encode(b).decode('ascii').rstrip('=')
    return '$pbkdf2-sha256$i={},l=32${}${}'.format(rounds, b64(salt), b64(digest))


def server_hkey(name, pw_hash):
    """The key the sync server gives this user at sign-in: the SHA-1 of the
    'name:hash' entry it was started with. Lets the backup job sign in to this
    server as the user without the password."""
    return hashlib.sha1('{}:{}'.format(name, pw_hash).encode('utf-8')).hexdigest()


def sync_name(user_name, taken=()):
    """A folder-safe sync user name from a library user name, unique among `taken`."""
    base = re.sub(r'[^a-z0-9._-]+', '-', (user_name or '').lower()).strip('-.') or 'user'
    name, n = base, 2
    while name in taken:
        name = '{}-{}'.format(base, n)
        n += 1
    return name


def new_password():
    """A sync password that is easy to type on an e-reader: five groups of four
    lowercase letters and digits, without the look-alikes."""
    alphabet = 'abcdefghjkmnpqrstuvwxyz23456789'
    return '-'.join(''.join(secrets.choice(alphabet) for _ in range(4)) for _ in range(5))


class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        os.chmod(self.root, 0o700)
        self.path = self.root / 'anki.sqlite3'
        with closing(self._db()) as db, db:
            db.execute('''create table if not exists users (
                user_id integer primary key,
                name text unique not null,
                pw_hash text,
                ankiweb_user text,
                ankiweb_hkey text,
                ankiweb_endpoint text,
                updated real not null)''')
            db.execute('''create table if not exists runs (
                user_id integer not null,
                source text not null,
                at real not null,
                ok integer not null,
                message text,
                primary key (user_id, source))''')
        os.chmod(self.path, 0o600)

    def _db(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    # --- paths -------------------------------------------------------------

    @property
    def server_dir(self):
        return self.root / 'server'

    def mirror_dir(self, user_id, source):
        return self.root / 'mirrors' / str(int(user_id)) / source

    def backup_dir(self, user_id):
        return self.root / 'backups' / str(int(user_id))

    # --- users -------------------------------------------------------------

    def get(self, user_id):
        with closing(self._db()) as db:
            row = db.execute('select * from users where user_id = ?', (user_id,)).fetchone()
            return dict(row) if row else None

    def all(self):
        with closing(self._db()) as db:
            return [dict(r) for r in db.execute('select * from users order by user_id')]

    def ensure(self, user_id, user_name):
        row = self.get(user_id)
        if row:
            return row
        with closing(self._db()) as db, db:
            taken = {r[0] for r in db.execute('select name from users')}
            db.execute('insert into users (user_id, name, updated) values (?, ?, ?)',
                       (user_id, sync_name(user_name, taken), time.time()))
        return self.get(user_id)

    def set_password(self, user_id, user_name):
        """A new sync password for the user: returns it (to show once)."""
        self.ensure(user_id, user_name)
        password = new_password()
        with closing(self._db()) as db, db:
            db.execute('update users set pw_hash = ?, updated = ? where user_id = ?',
                       (phc_hash(password), time.time(), user_id))
        return password

    def clear_password(self, user_id):
        with closing(self._db()) as db, db:
            db.execute('update users set pw_hash = null, updated = ? where user_id = ?', (time.time(), user_id))

    def set_ankiweb(self, user_id, user_name, email, hkey, endpoint=None):
        self.ensure(user_id, user_name)
        with closing(self._db()) as db, db:
            db.execute('update users set ankiweb_user = ?, ankiweb_hkey = ?, ankiweb_endpoint = ?, updated = ? '
                       'where user_id = ?', (email, hkey, endpoint, time.time(), user_id))

    def set_ankiweb_endpoint(self, user_id, endpoint):
        with closing(self._db()) as db, db:
            db.execute('update users set ankiweb_endpoint = ? where user_id = ?', (endpoint, user_id))

    def clear_ankiweb(self, user_id):
        with closing(self._db()) as db, db:
            db.execute('update users set ankiweb_user = null, ankiweb_hkey = null, ankiweb_endpoint = null, '
                       'updated = ? where user_id = ?', (time.time(), user_id))

    def server_users(self):
        """(name, hash) of everyone who may sync with this server."""
        with closing(self._db()) as db:
            return [(r['name'], r['pw_hash']) for r in
                    db.execute('select name, pw_hash from users where pw_hash is not null order by user_id')]

    # --- runs --------------------------------------------------------------

    def record(self, user_id, source, ok, message=''):
        with closing(self._db()) as db, db:
            db.execute('insert or replace into runs (user_id, source, at, ok, message) values (?, ?, ?, ?, ?)',
                       (user_id, source, time.time(), 1 if ok else 0, (message or '')[:500]))

    def runs(self, user_id):
        with closing(self._db()) as db:
            return {r['source']: dict(r) for r in db.execute('select * from runs where user_id = ?', (user_id,))}

    def backups(self, user_id):
        d = self.backup_dir(user_id)
        if not d.is_dir():
            return []
        out = []
        for p in sorted(d.glob('*.colpkg'), reverse=True):
            st = p.stat()
            out.append({'name': p.name, 'size': st.st_size, 'mtime': st.st_mtime})
        return out
