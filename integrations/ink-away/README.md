# Ink Away sync

This integration lets Ink Away 4.7.0 synchronize through a Calibre-Web NG
installation. It uses a separate SQLite database in the Calibre-Web application
configuration directory; it does not write to calibre's `metadata.db` or turn
OPDS itself into a sync service. Each reader receives its own revocable token,
and each Calibre-Web user's files are isolated.

## Server

Run the application behind HTTPS. The client refuses plain HTTP and verifies
the server certificate. Make sure your normal private backups cover the new
`ink-sync/ink-sync.sqlite3` database as well as `app.db` and `metadata.db`.
The included updater accepts `--optional-database` for a file that does not yet
exist. Tokens grant access to that user's synced ink and must be kept private.

As the application service account, create a token for an existing non-guest
Calibre-Web user, writing it to a new private file:

```sh
python scripts/ink-sync-token.py \
  --app-db /path/to/config/app.db \
  --sync-db /path/to/config/ink-sync/ink-sync.sqlite3 \
  create --user YOUR_USER --label READER_NAME --output /private/path/reader.token
```

The command does not print the token. Transfer it to the reader securely and
enter it on the Ink Away connection screen, then delete the token file. Create a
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

Install the official [Ink Away 4.7.0 release](https://github.com/EmirErtorer/ink-away.koplugin/releases/tag/v4.7.0)
and close KOReader. Apply this integration from a machine with Python 3 and
`patch`, selecting a new backup directory outside the plugin folder:

```sh
python integrations/ink-away/install.py /path/to/ink-away.koplugin \
  --backup-dir /private/path/ink-away-before-calibre
```

Restart KOReader, open Ink Away → Cloud sync → Connect Calibre-Web NG, enter
your HTTPS library address and that reader's token. Under **What to sync**, turn
on **ink on book pages** on each reader; Ink Away leaves it off by default.
Notebooks and book notes have their own switches. Put the same book file on
both readers and use **Sync now** before and after changing devices.

This patch is tied to Ink Away 4.7.0. An Ink Away update may replace it; check
compatibility before updating and do not apply it blindly to another release.
The original plugin is MIT licensed; its licence is included here.

## What syncs

Ink Away matches book ink by checksum, carries its own notebooks and book notes,
and combines compatible concurrent book strokes. It does not synchronize
KOReader's regular highlights or reading position; those need their own sync.
Ink Away's conflict and safety-copy behavior still applies. A stroke erased on
only one offline reader may return after a merge.

The server keeps revision history and caps each file at 64 MiB and each user's
stored history at 512 MiB or 10,000 revisions. It refuses writes at the limit
rather than deleting old data. Check backups, quota, and conflict handling with
noncritical sample EPUB and PDF files before relying on it.
