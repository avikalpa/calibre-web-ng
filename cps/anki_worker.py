"""Anki jobs that run in their own process, with Anki's own Python library.

Calibre-Web serves requests on one event loop that Anki's library would block,
so everything that talks to AnkiWeb or the sync server runs here instead, as

    python -m cps.anki_worker login   --root DIR [--endpoint URL]   (email, then password, on stdin)
    python -m cps.anki_worker backup  --root DIR --user ID [--source ankiweb|server]
    python -m cps.anki_worker backup-all --root DIR
    python -m cps.anki_worker adopt   --root DIR --user ID

and prints one JSON object. A backup keeps a client copy of the collection in
step with its source (AnkiWeb, or this library's sync server) and writes a
dated .colpkg from it. The copy only ever downloads: when Anki asks for a full
sync that could only be an upload, the backup is skipped and says why. "adopt"
is the one job that uploads: it replaces the user's collection on this server
with their AnkiWeb copy, after backing up what the server held.
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

from .anki_store import Store, server_hkey

KEEP_BACKUPS = 14          # per source
MEDIA_TIMEOUT = 3600       # seconds


def local_endpoint():
    return 'http://127.0.0.1:{}/'.format(os.environ.get('ANKI_SYNC_PORT', '27701'))


def _anki():
    from anki.collection import Collection
    from anki.sync import SyncAuth
    from anki.sync_pb2 import SyncCollectionResponse
    return Collection, SyncAuth, SyncCollectionResponse


def _open(folder):
    Collection, _a, _r = _anki()
    folder.mkdir(parents=True, exist_ok=True)
    return Collection(str(folder / 'collection.anki2'))


def _wait_media(col):
    deadline = time.time() + MEDIA_TIMEOUT
    time.sleep(0.5)
    while col.media_sync_status().active:
        if time.time() > deadline:
            col.abort_media_sync()
            raise RuntimeError('media sync took longer than an hour')
        time.sleep(1)


def login(args):
    email = sys.stdin.readline().strip()
    password = sys.stdin.readline().rstrip('\n')
    with tempfile.TemporaryDirectory() as tmp:
        col = _open(Path(tmp))
        try:
            auth = col.sync_login(email, password, args.endpoint or None)
        finally:
            col.close()
    return {'ok': True, 'hkey': auth.hkey, 'endpoint': auth.endpoint or None}


def _source_auth(store, row, source):
    _c, SyncAuth, _r = _anki()
    if source == 'ankiweb':
        if not row.get('ankiweb_hkey'):
            return None
        return SyncAuth(hkey=row['ankiweb_hkey'], endpoint=row.get('ankiweb_endpoint') or None)
    if not row.get('pw_hash'):
        return None
    return SyncAuth(hkey=server_hkey(row['name'], row['pw_hash']), endpoint=local_endpoint())


def _sync_down(store, user_id, source, auth):
    """Bring the client copy of `source` up to date, downloading only."""
    _c, SyncAuth, Resp = _anki()
    folder = store.mirror_dir(user_id, source)
    col = _open(folder)
    try:
        out = col.sync_collection(auth, False)
        if out.new_endpoint and source == 'ankiweb':
            store.set_ankiweb_endpoint(user_id, out.new_endpoint)
            auth = SyncAuth(hkey=auth.hkey, endpoint=out.new_endpoint)
        req = out.required
        if req in (Resp.FULL_SYNC, Resp.FULL_DOWNLOAD):
            # (the copy never changes itself, so when Anki offers a choice the source wins)
            col.close_for_full_sync()
            col.full_upload_or_download(auth=auth, server_usn=out.server_media_usn, upload=False)
            col.reopen(after_full_sync=True)
        elif req == Resp.FULL_UPLOAD:
            return col, auth, 'the {} copy is empty: nothing to back up yet'.format(
                'AnkiWeb' if source == 'ankiweb' else 'server')
        col.sync_media(auth)
        _wait_media(col)
        return col, auth, None
    except Exception:
        col.close()
        raise


def backup_one(store, user_id, source):
    row = store.get(user_id)
    if not row:
        return {'ok': False, 'error': 'no such user'}
    auth = _source_auth(store, row, source)
    if auth is None:
        return {'ok': True, 'skipped': 'not set up'}
    try:
        col, auth, skipped = _sync_down(store, user_id, source, auth)
    except Exception as err:   # (Anki's errors carry readable text)
        store.record(user_id, source, False, str(err))
        return {'ok': False, 'error': str(err)}
    try:
        if skipped:
            store.record(user_id, source, True, skipped)
            return {'ok': True, 'skipped': skipped}
        cards = col.card_count()
        if cards == 0:
            store.record(user_id, source, True, 'empty: nothing to back up')
            return {'ok': True, 'skipped': 'empty'}
        out_dir = store.backup_dir(user_id)
        out_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(out_dir, 0o700)
        name = '{}-{}.colpkg'.format(source, time.strftime('%Y%m%d-%H%M%S'))
        tmp = out_dir / ('.' + name)
        col.export_collection_package(str(tmp), include_media=True, legacy=False)
        os.chmod(tmp, 0o600)
        tmp.rename(out_dir / name)
        olds = sorted(out_dir.glob(source + '-*.colpkg'), reverse=True)[KEEP_BACKUPS:]
        for p in olds:
            p.unlink()
        msg = '{} cards'.format(cards)
        store.record(user_id, source, True, msg)
        return {'ok': True, 'file': name, 'cards': cards}
    except Exception as err:
        store.record(user_id, source, False, str(err))
        return {'ok': False, 'error': str(err)}
    finally:
        col.close()


def backup(args):
    store = Store(args.root)
    sources = [args.source] if args.source else ['ankiweb', 'server']
    return {'ok': True, 'results': {s: backup_one(store, args.user, s) for s in sources}}


def backup_all(args):
    store = Store(args.root)
    out = {}
    for row in store.all():
        out[str(row['user_id'])] = {s: backup_one(store, row['user_id'], s) for s in ('ankiweb', 'server')}
    return {'ok': True, 'results': out}


def adopt(args):
    """Replace the user's collection on this server with their AnkiWeb copy."""
    _c, SyncAuth, Resp = _anki()
    store = Store(args.root)
    row = store.get(args.user)
    if not row or not row.get('pw_hash'):
        return {'ok': False, 'error': 'set a sync password for this server first'}
    # the AnkiWeb copy as it is now, and the server's as it was
    first = backup_one(store, args.user, 'ankiweb')
    if not first.get('ok') or first.get('skipped'):
        return {'ok': False, 'error': 'could not back up from AnkiWeb: {}'.format(
            first.get('error') or first.get('skipped'))}
    backup_one(store, args.user, 'server')
    auth = SyncAuth(hkey=server_hkey(row['name'], row['pw_hash']), endpoint=local_endpoint())
    with tempfile.TemporaryDirectory() as tmp:
        src = store.mirror_dir(args.user, 'ankiweb')
        shutil.copy2(src / 'collection.anki2', Path(tmp) / 'collection.anki2')
        if (src / 'collection.media').is_dir():
            shutil.copytree(src / 'collection.media', Path(tmp) / 'collection.media')
        col = _open(Path(tmp))
        try:
            cards = col.card_count()
            col.close_for_full_sync()
            col.full_upload_or_download(auth=auth, server_usn=None, upload=True)
            col.reopen(after_full_sync=True)
            col.sync_media(auth)
            _wait_media(col)
        finally:
            col.close()
    # the server's own copy follows, so its next backup starts from here
    shutil.rmtree(store.mirror_dir(args.user, 'server'), ignore_errors=True)
    store.record(args.user, 'server', True, 'replaced with the AnkiWeb copy ({} cards)'.format(cards))
    return {'ok': True, 'cards': cards}


def main(argv=None):
    p = argparse.ArgumentParser(prog='anki_worker')
    p.add_argument('job', choices=['login', 'backup', 'backup-all', 'adopt'])
    p.add_argument('--root', required=True)
    p.add_argument('--user', type=int)
    p.add_argument('--source', choices=['ankiweb', 'server'])
    p.add_argument('--endpoint')
    args = p.parse_args(argv)
    os.umask(0o077)
    try:
        out = {'login': login, 'backup': backup, 'backup-all': backup_all, 'adopt': adopt}[args.job](args)
    except Exception as err:
        out = {'ok': False, 'error': str(err) or err.__class__.__name__}
    print(json.dumps(out))
    return 0 if out.get('ok') else 1


if __name__ == '__main__':
    sys.exit(main())
