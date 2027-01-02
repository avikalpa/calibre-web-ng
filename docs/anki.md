# Anki sync and AnkiWeb backups

Calibre-Web NG can be the Anki sync server for everyone with an account on the library. It runs Anki's own
server (`python -m anki.syncserver`, from the `anki` package), so the collection on the library is
exactly what AnkiWeb would hold, and every Anki client works with it unchanged. Install the package
into the virtual environment (`pip install "anki>=26.11,<27"`, or the `anki` extra) and restart.

There is no separate Anki account. Sign in from any Anki client with the library username and
password, against the server address `https://<library>/anki/`. In Anki: *Preferences, Syncing,
Self-hosted sync server*. In AnkiDroid: *Settings, Sync, Custom sync server*. Calibre-Web answers
that sign-in itself, by the same rules as its own sign-in page (LDAP included, never Guest), and
hands the client the key Anki's server expects. The server never sees the password: it knows each
user only by a random secret the library made for them. Changing the library password signs every
device out of Anki sync, and so does deleting the user.

Each user's page, **Profile, Anki sync and backups**, offers:

- **Sign out every device.** The collection on the library is kept; devices sign in again.
- **Connect AnkiWeb.** The AnkiWeb password is sent to AnkiWeb once for a sign-in key, and is not
  stored. The library then keeps a copy of the AnkiWeb collection up to date once a day, writes a
  dated `.colpkg` (the last 14 are kept, downloadable from the page, openable with Anki's *File,
  Import*), and does the same for the user's collection on the library itself. These copies only
  ever download: nothing on AnkiWeb changes.
- **Copy AnkiWeb collection here.** Replaces the user's collection on the library with the AnkiWeb
  one (backing up what the library held first). Point each device at the library afterwards; Anki
  asks once whether to download, and the answer is to download from the server.

The server is a child process of Calibre-Web, started once someone has signed in and restarted when
the set of signed-in users changes. It listens on `127.0.0.1:27701` (`ANKI_SYNC_HOST`,
`ANKI_SYNC_PORT`). Requests to `/anki/` are passed through by Calibre-Web itself, which is enough
for everyday syncing. For large collections you may route `/anki/` straight to the sync server in
your web server (and allow large request bodies there), but keep `/anki/sync/hostKey` going to
Calibre-Web: that is the sign-in, and the sync server cannot check a library password. On Python
older than 3.14 the sign-in needs the `zstandard` package (part of the `anki` extra). Its data lives
in `anki/` beside `app.db`.

Test status: run against Anki 26.11's own server and client library. Anki's Python client and a
Rust client built on Anki's sync code both sign in with a library password and get the same key, a
wrong password is refused with Anki's usual message, full and media syncs pass through, and after a
password change the old key is refused and the new password signs in. Backups from AnkiWeb and from
the library are written and re-synced, the copy to the library is downloaded whole by a fresh
device (cards and media), and a download-only copy of a real AnkiWeb account (including AnkiWeb's
move to another sync host) completes without changing it.
