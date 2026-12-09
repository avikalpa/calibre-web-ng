#!/usr/bin/env python3
"""Manage Ink Away sync: device tokens (create, list, revoke) and storage (usage, prune)."""
import argparse
import importlib.util
import os
from pathlib import Path
import sqlite3
import time
import urllib.parse

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('ink_sync_store', root / 'cps/ink_sync_store.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app-db', type=Path, help='Calibre-Web app.db; required to create a token')
    parser.add_argument('--sync-db', required=True, type=Path)
    sub = parser.add_subparsers(dest='action', required=True)
    create = sub.add_parser('create')
    create.add_argument('--user', required=True)
    create.add_argument('--label', required=True)
    create.add_argument('--output', required=True, type=Path)
    create.add_argument('--address', help='your library\'s https address; the output file then holds the address and the '
                        'token, ready to copy to a reader as calibre-connect.txt')
    revoke = sub.add_parser('revoke')
    target = revoke.add_mutually_exclusive_group(required=True)
    target.add_argument('--token-file', type=Path)
    target.add_argument('--label', help='revoke every token with this exact label')
    sub.add_parser('list', help='show token ids, owners, labels and dates; never the tokens')
    sub.add_parser('usage', help='show stored bytes and revisions per user against the limit')
    sub.add_parser('prune', help='apply the retention policy now and report how many revisions were removed')
    args = parser.parse_args()
    store = mod.Store(args.sync_db)
    if args.action == 'usage':
        for row in store.usage():
            print('user=%s files=%d revisions=%d stored=%.1f MiB of %.0f MiB' % (
                row['user_id'], row['files'], row['revisions'], row['stored_bytes'] / 2**20, row['limit_bytes'] / 2**20))
        return
    if args.action == 'prune':
        print('Removed', store.prune(), 'revisions')
        return
    if args.action == 'list':
        for row in store.list_tokens():
            print(row['id'], 'user=' + str(row['user_id']), time.strftime('%Y-%m-%d', time.gmtime(row['created'])), row['label'])
        return
    if args.action == 'revoke':
        if args.label is not None:
            count = store.revoke_label(args.label)
            if not count:
                raise SystemExit('No token has that label')
            print('Revoked', count, 'token' + ('' if count == 1 else 's'))
        else:
            store.revoke_token(args.token_file.read_text().strip())
            print('Token revoked')
        return
    if args.app_db is None:
        raise SystemExit('--app-db is required to create a token')
    uri = 'file:' + urllib.parse.quote(str(args.app_db.resolve(strict=True)), safe='/') + '?mode=ro'
    db = sqlite3.connect(uri, uri=True)
    try:
        user = db.execute('SELECT id, name, role FROM user WHERE lower(name)=lower(?)', (args.user,)).fetchone()
    finally:
        db.close()
    if args.address is not None and not (args.address.startswith('https://') and len(args.address.split()) == 1):
        raise SystemExit('--address must be an https:// address without spaces')
    if not user or user[1].lower() == 'guest' or (user[2] & (1 << 5)):
        raise SystemExit('A non-anonymous Calibre-Web user is required')
    fd = os.open(args.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    token = None
    try:
        token = store.add_token(user[0], args.label)
        with os.fdopen(fd, 'w') as out:
            out.write((args.address + '\n' if args.address else '') + token + '\n')
    except BaseException:
        if token:
            store.revoke_token(token)
        args.output.unlink(missing_ok=True)
        raise
    print('Token saved to the requested private file')


if __name__ == '__main__':
    main()
