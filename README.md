# Calibre-Web NG

**Your books and your handwriting, served from one private library.**

[Calibre-Web](https://github.com/janeczku/calibre-web) is workhorse software for serving a calibre
library, and it looks like an admin panel. It drops a book from a shelf you curated by hand the
moment you archive it, and it stops at books: the notes you write on an e-reader go to somebody
else's cloud, or nowhere. This is my fork. It syncs handwriting from KOReader through the same
server that holds the books, so calibre plus this one service is the whole stack.

![A library of public-domain books in Calibre-Web NG](docs/screenshots/library.png)

## What's different here

- **Handwriting sync, built in.** With the [Ink Away](https://github.com/EmirErtorer/ink-away.koplugin)
  KOReader plugin, notebooks, per-book notes and ink on book pages sync between Kobo, Android and
  Linux readers through a private SQLite database beside `app.db`. No separate sync service, no
  cloud account. See [Handwriting across your readers](#handwriting-across-your-readers).
- **Pair a reader by dropping a file.** One command writes `calibre-connect.txt`; copy it to the
  reader, tap Connect, and the plugin signs in and deletes the file. Nobody types a 43-character
  token on e-ink. Each reader has its own token, and you can list and revoke one without holding it,
  which matters when a reader is lost.
- **History that cannot end sync.** Each file keeps its current version and a bounded history (the
  newest ten older revisions under thirty days old, at least three). When the per-user limit is
  reached, old history is pruned first; a write is refused only if the live files alone do not fit.
- **Your Anki server, and a backup of AnkiWeb.** The library can run Anki's own sync server, so Anki
  desktop, AnkiDroid and KOReader sync flashcards with it instead of (or as well as) AnkiWeb, and it
  keeps a daily, download-only copy of each user's AnkiWeb collection. See
  [Anki flashcards](#anki-flashcards).
- **A calmer interface.** A revised theme, typography and library layout instead of the admin-panel
  look.
- **Archived books stay on their shelves.** A book you explicitly placed on a shelf stays there
  after you archive it.
- **Metadata search that says what went wrong.** Open Library results come with the work's cover, first
  publication year and description, without passing off an arbitrary edition's ISBN or publisher as
  yours. When a source fails, the page names it. Google Books needs a free key: see
  [Covers and metadata from Google Books](#covers-and-metadata-from-google-books).
- **Uploads never overwrite a format.** Uploading a format the book already has is refused instead
  of silently replacing the file.
- **Updates that stop before touching your database.** The [example updater](scripts/README.md)
  stages a release, runs the tests before stopping the service, takes verified SQLite backups
  (the ink database included), switches back if the new release does not answer, and holds any update
  that touches schema or migration code for a person to review.

## Start using it

Calibre-Web's own documentation covers prerequisites and configuration:

- [Installation (pip, manual, Docker)](https://github.com/janeczku/calibre-web#installation)
- [Wiki](https://github.com/janeczku/calibre-web/wiki) for Google Drive, LDAP/OAuth, Kobo sync, and
  troubleshooting

The upstream PyPI package and container images install upstream Calibre-Web, not this fork. To run
the fork, clone it and follow the upstream
[manual installation guide](https://github.com/janeczku/calibre-web/wiki/Manual-installation) for
the checkout:

```
git clone https://github.com/avikalpa/calibre-web-ng.git
cd calibre-web-ng
```

It uses your calibre library and Calibre-Web's application database. **Back up both before
pointing it at an existing installation.** For unattended updates of an existing Linux
installation, see the [updater and systemd examples](scripts/README.md).

## Covers and metadata from Google Books

If Google Books never finds anything, the cause is usually the missing key. Requests without one
share a single daily quota with every other server that has none, and it is normally spent: Google
answers `429 Quota exceeded` whatever you search for. A key of your own is free and has its own daily
quota.

1. In the Google Cloud console, pick or create a project and
   [enable the Books API](https://console.cloud.google.com/apis/library/books.googleapis.com).
2. Under **APIs & Services > Credentials**, choose **Create credentials > API key**. Restrict the key
   to the Books API, so a leaked key is good for nothing else.
3. Give it to Calibre-Web NG in one of these ways. The first one set wins:

| where | how | takes effect |
|---|---|---|
| Admin page | **Admin > Edit Basic Configuration > Feature Configuration > Google Books API Key** | on save |
| Environment | `GOOGLE_BOOKS_API_KEY=your-key` | on restart |
| File | `GOOGLE_BOOKS_API_KEY_FILE=/path/to/file`, the file holding only the key | at the next search |

The admin page stores the key in `app.db`, and therefore in its backups. The other two keep it out of
the database. With systemd, put the variable in a file only root can read and add this to the service:

```ini
[Service]
EnvironmentFile=/etc/calibre-web-ng.env
```

The file variant suits Docker and systemd secrets. The key is sent in a request header, so it does not
appear in the log when a search fails. If Google Books is still listed under "Not searched" once a key
is set, the log has Google's answer: `403` usually means the Books API is not enabled in that project
or the key is restricted to another API, and `429` means the day's quota is used up.

## Handwriting across your readers

[Ink Away](https://github.com/EmirErtorer/ink-away.koplugin) is a KOReader plugin for handwriting.
It has three kinds of content, and the fork can sync each of them between any readers that run
KOReader with the plugin (Android, Linux desktop or laptop, and Kobo):

- **Notebooks and drawings.** Multi-page notebooks (lined, grid, dotted or planner paper) and
  single-canvas drawings, kept in Ink Away's own library. Synced by default.
- **Book notes.** A notebook kept for each book you read. Synced by default.
- **Ink on book pages.** What you write on the pages of an EPUB or PDF, anchored to the text.
  Off by default in Ink Away: turn on **Ink on book pages** under *What to sync*, on every reader.

Setup is one revocable token per reader; see the [integration guide](integrations/ink-away/README.md).
Things worth knowing before you rely on it:

- Books are matched between readers by file checksum, so every reader needs the **same book file**.
- **PDF ink lands where you drew it; EPUB ink follows its text.** A PDF has fixed pages, so ink keeps
  its place on the page. In a reflowable EPUB, ink is stored as a position relative to a nearby word,
  so on a reader with a different screen, font size or margins the stroke moves with that word and can
  look offset, and it moves again when you resize the window. The synced data is identical; only the
  layout differs. Draw close to the text you mean to mark, and use PDF where exact placement matters.
- A book's ink is held back while that book is **open** on a reader, so a sync you start in the
  middle of reading uploads everything except that book. Close the book (or leave it) and the ink is
  sent; open it on another reader and the newer ink is fetched.
- KOReader's own highlights and reading position are not part of this; they need KOReader's
  separate progress sync.
- Patch status: the provider patch targets Ink Away 4.7.0 exactly and refuses anything else.
- Test status: the server, the plugin patch and the sync engine are covered by automated tests.
  By hand, ink drawn on an Android phone was synced through a live server and appeared on a Linux
  desktop reader for both an EPUB (where it follows its text, as above) and a PDF (where it landed
  exactly), with no conflicts or errors. A Kobo Libra Colour connected through `calibre-connect.txt` and synced with
  no errors. Not yet tried by hand: the opposite direction (Linux to Android), ink drawn on the Kobo
  arriving on another reader, and two readers editing the same book while one is offline.

## Anki flashcards

The fork can be the Anki sync server for everyone with an account on the library. It runs Anki's own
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

## Your library from anywhere, without exposing it

A library you host yourself is private by default, which also means it is unreachable once you
leave the house. You do not have to put it on the public internet to fix that. A mesh VPN such as
[Tailscale](https://tailscale.com) gives your own devices (phone, laptop, tablet,
e-reader) a private network that follows them. Your library keeps no public address; only devices
you have signed in can reach it. Tailscale has a free personal tier at the time of writing; check
its current terms.

Two ways to set it up, both done outside Calibre-Web NG, which has no Tailscale code of its own:

- **Put Tailscale on the server (or on the machine in front of it).** Reach it from anywhere by its
  tailnet name. `tailscale serve` can give that name HTTPS with a publicly trusted certificate,
  which matters below.
- **Put Tailscale on one machine at home and let it advertise your home network** (a subnet
  router). Your devices reach the library by its normal home address from anywhere. On a device
  that is itself on that home network, turn off route acceptance (`--accept-routes=false`) or it can
  pull its own home traffic into the tunnel.

Two requirements to know about:

- **HTTPS with a real certificate.** The Ink Away provider only talks HTTPS and verifies the
  certificate against the reader's built-in certificate authorities, so a private certificate
  authority or plain HTTP will not work. A `tailscale serve` name or a certificate for your own
  domain does.
- **Use of an HTTP proxy breaks Ink Away sync.** If KOReader has an HTTP proxy configured, the
  provider refuses to run. That rules out Tailscale's userspace/proxy mode on a reader; it needs the
  normal network-interface mode.

Phones and laptops are straightforward: install the Tailscale app and sign in. Always-on VPNs can
cost battery, especially on Android, so many people turn it on only when away from home. An
e-reader is harder. For a Kobo, [kobo-private-stack](https://github.com/avikalpa/kobo-private-stack)
keeps Tailscale off at home (it recognises home by the Wi-Fi name) and stops it when the Wi-Fi
goes; on a Libra Colour, a start from its menu reached this library over the tunnel from a phone
hotspot. The
[Kobo agent skill](https://github.com/avikalpa/kobo-agent-skill) walks through the whole setup.

## Scope and provenance

- Forked from Calibre-Web commit `336f41824cf8b94f791254f68ca33683c0993f8e`.
- Separate from [Calibre-Web NextGen](https://github.com/new-usemame/Calibre-Web-NextGen).
- I maintain this for my own library. Issues and pull requests are welcome, but I may be slow, and
  changes that belong upstream are better sent upstream.

## Licence and credits

Calibre-Web is the work of [janeczku](https://github.com/janeczku/calibre-web) and its
[contributors](https://github.com/janeczku/calibre-web/graphs/contributors), and descends from
[mutschler/calibreserver](https://github.com/mutschler/calibreserver). This fork keeps their
copyright notices and the same **GPL-3.0** licence ([`LICENSE`](LICENSE)). The bundled fonts,
[Instrument Sans](https://fonts.google.com/specimen/Instrument+Sans) and
[Newsreader](https://fonts.google.com/specimen/Newsreader), are under the **SIL Open Font License
1.1**; their notices sit beside the font files and must travel with them. The screenshot shows a
demonstration library of Project Gutenberg books.
