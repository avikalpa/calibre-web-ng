# Handwriting sync

Ink Away is a KOReader plugin for writing on books and in notebooks. This library can keep that handwriting and
pass it between your readers. This page is about the server's side: what it stores, how readers sign in, and how
to get an older version back.

The handwriting lives in its own database, `ink-sync/ink-sync.sqlite3`, beside `app.db`; calibre's `metadata.db`
is not touched. Each reader has its own token, which you can revoke, and each user's files are kept apart.

## Server

Run the application behind HTTPS. The client refuses plain HTTP and verifies
the server certificate. Make sure your normal private backups cover the new
`ink-sync/ink-sync.sqlite3` database as well as `app.db` and `metadata.db`.
The included updater accepts `--optional-database` for a file that does not yet
exist. Tokens grant access to that user's synced ink and must be kept private.

A reader signs in with the library's own username and password; there is no
second account to make. Ink Away sends them once to `/api/ink-sync/v1/login`,
which checks them by the same rules as the sign-in page (LDAP included, never
Guest) and answers with a token for that reader. Only the token is kept on the
reader. Signing in again from the same kind of device replaces its old token;
other readers stay signed in.

A token can also be made without the password, for a reader you set up for
someone else. As the application service account, create one for an existing
non-guest Calibre-Web user, writing it to a new private file:

```sh
python scripts/ink-sync-token.py \
  --app-db /path/to/config/app.db \
  --sync-db /path/to/config/ink-sync/ink-sync.sqlite3 \
  create --user YOUR_USER --label READER_NAME --output /private/path/reader.token
```

The command does not print the token. Transfer it to the reader securely and
enter it on the Ink Away connection screen, then delete the token file.

Typing a 43-character token on an e-ink screen is slow, so there is a shortcut. Add
`--address https://your.library.example` and name the output `calibre-connect.txt`: the file then holds
the address and the token. Copy it (USB, or any private route) into the reader's KOReader folder,
inside `inkaway-sync/` (on a Kobo `.adds/koreader/inkaway-sync/`, on Android `koreader/inkaway-sync/`),
then open Ink Away, Cloud sync, **Connect Calibre-Web NG**. It reads the file, connects, and deletes
it; if anything is wrong it keeps the file and shows an error. Without the file, the screen asks for
the address, the username and the password. Create a
different token for each reader, with a distinct label.

Tokens can be inspected and revoked without holding them, which is what you need
when a reader is lost. `list` shows an identifier, the owner's id, the creation
date and the label, never a token:

```sh
python scripts/ink-sync-token.py --sync-db /path/to/config/ink-sync/ink-sync.sqlite3 list
python scripts/ink-sync-token.py --sync-db /path/to/config/ink-sync/ink-sync.sqlite3 revoke --label READER_NAME
```

`revoke --token-file /private/path/reader.token` still works when you kept the file. Remove temporary token copies when you
no longer need them, and do not put tokens in a repository, email or logs.

## Reader

Install [Ink Away](https://github.com/avikalpa/ink-away.koplugin/releases/latest), the copy that knows how to
talk to this library. (The original Ink Away does not.) It updates itself afterwards, under Settings, Updates.

Restart KOReader, open Ink Away, Cloud sync, **Connect Calibre-Web NG**, and enter your library's HTTPS address,
username and password. Under **What to sync**, turn on **ink on book pages** on each reader; it is off at first.
Put the same book file on every reader: a book is recognised by its contents, so it can have another name or
be in another folder.

## What syncs

Ink Away matches book ink by checksum, carries its own notebooks and book notes,
and combines compatible concurrent book strokes. It does not synchronize
KOReader's regular highlights or reading position; those need their own sync.
Ink Away's conflict and safety-copy behavior still applies. A stroke erased on
only one offline reader may return after a merge.

The server keeps the current version of every file plus a bounded history, so a bad sync can be
rolled back without the history growing forever. Defaults, each overridable by an environment
variable of the service:

| Rule | Default | Variable |
|---|---|---|
| Older revisions kept per file | newest 10, and only those under 30 days old | `INK_SYNC_KEEP_REVISIONS`, `INK_SYNC_KEEP_DAYS` |
| Newest older revisions always kept, whatever their age | 3 | `INK_SYNC_MIN_KEEP` |
| Bytes of older revisions per file | 256 MiB, oldest dropped first | `INK_SYNC_PATH_HISTORY_MB` |
| Record of a deleted file | removed after 90 days | `INK_SYNC_TOMBSTONE_DAYS` |
| Everything stored for one user | 2 GiB | `INK_SYNC_QUOTA_MB` |
| Largest single file | 64 MiB | `INK_SYNC_MAX_FILE_MB` |

The current version is never removed. When a write would pass the user's limit, the server first
prunes old history down to the newest older revision of each file and only refuses the write if the
current files alone do not fit, so sync does not lock up because of history. Files are stored twice
inside the database (as the current file and as a history entry), and the limit counts both.
A reader that stays offline longer than the deletion-record period and still holds a deleted file
will upload it again as a new file. Check usage and prune on demand:

```sh
python scripts/ink-sync-token.py --sync-db /path/to/config/ink-sync/ink-sync.sqlite3 usage
python scripts/ink-sync-token.py --sync-db /path/to/config/ink-sync/ink-sync.sqlite3 prune
```

Check backups, quota, and conflict handling with noncritical sample EPUB and PDF files before relying
on it. The database is backed up whole, so a large store makes each backup large.
