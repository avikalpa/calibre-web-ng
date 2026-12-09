#!/usr/bin/env python3
"""Create or revoke a device-scoped Ink Away sync token without printing it."""
import argparse
import importlib.util
import os
from pathlib import Path
import sqlite3
import urllib.parse

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('ink_sync_store', root / 'cps/ink_sync_store.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app-db', required=True, type=Path)
    parser.add_argument('--sync-db', required=True, type=Path)
    sub = parser.add_subparsers(dest='action', required=True)
    create = sub.add_parser('create')
    create.add_argument('--user', required=True)
    create.add_argument('--label', required=True)
    create.add_argument('--output', required=True, type=Path)
    revoke = sub.add_parser('revoke')
    revoke.add_argument('--token-file', required=True, type=Path)
    args = parser.parse_args()
    store = mod.Store(args.sync_db)
    if args.action == 'revoke':
        store.revoke_token(args.token_file.read_text().strip())
        print('Token revoked')
        return
    uri = 'file:' + urllib.parse.quote(str(args.app_db.resolve(strict=True)), safe='/') + '?mode=ro'
    db = sqlite3.connect(uri, uri=True)
    try:
        user = db.execute('SELECT id, name, role FROM user WHERE lower(name)=lower(?)', (args.user,)).fetchone()
    finally:
        db.close()
    if not user or user[1].lower() == 'guest' or (user[2] & (1 << 5)):
        raise SystemExit('A non-anonymous Calibre-Web user is required')
    fd = os.open(args.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    token = None
    try:
        token = store.add_token(user[0], args.label)
        with os.fdopen(fd, 'w') as out:
            out.write(token + '\n')
    except BaseException:
        if token:
            store.revoke_token(token)
        args.output.unlink(missing_ok=True)
        raise
    print('Token saved to the requested private file')


if __name__ == '__main__':
    main()
