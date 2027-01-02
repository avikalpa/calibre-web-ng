# Calibre-Web NG

You keep your ebooks in calibre, run [Calibre-Web](https://github.com/janeczku/calibre-web) to serve them from a home server, and watch the rest of your reading drift elsewhere: e-reader handwriting goes to someone else's cloud, flashcards sit on another service, and archiving a book drops it from the shelf you curated by hand. This fork keeps the books, your handwriting and word lookups, and your flashcards behind one private login.

![A library of public-domain books in Calibre-Web NG](docs/screenshots/library.png)

## Who this is for

Use this if you keep ebooks in calibre, run or plan to run a small home server, and want a calmer web interface or read on KOReader (an open-source e-reader app) with a pen. Stay on plain [Calibre-Web](https://github.com/janeczku/calibre-web) if you only serve books or rely on upstream PyPI packages and container images: those install upstream, not this fork.

## What you get

- **Handwriting and lookups beside your books.** With [Ink Away](https://github.com/avikalpa/ink-away.koplugin) (a KOReader plugin for writing with a pen), notebooks, per-book notes, and ink on EPUB or PDF pages sync between Kobo, Android, and Linux readers through a private SQLite database beside `app.db` (Calibre-Web's application database). Dictionary lookups and Vocabulary Builder words also sync since Ink Away 4.9.0-anki.1. Older versions are kept so a bad sync can be undone: [what is stored, and for how long](docs/ink-sync.md).
- **Anki server and AnkiWeb backup.** Installing the `anki` extra runs Anki's own flashcard sync server at `https://<library>/anki/` using your library username and password, with no separate account. Each user can also keep daily, download-only `.colpkg` backups (the last 14 are kept) of both AnkiWeb (Anki's cloud service) and the library collection without modifying AnkiWeb; see [docs/anki.md](docs/anki.md).
- **A calmer interface.** A revised theme, typography and library layout instead of the admin-panel look.
- **Shelves and files stay as you left them.** An archived book keeps its place on a shelf you put it on, and an
  upload never silently replaces a format the book already has.
- **Metadata search that says what went wrong.** Open Library results come with the work's cover, first publication
  year and description, without guessing an edition's ISBN or publisher, and a source that fails is named. Google
  Books needs [a free key of your own](docs/google-books.md).
- **Updates that stop before touching your database.** The [example updater](scripts/README.md) runs the tests and
  takes verified SQLite backups before it switches releases, and holds schema changes for a person to review.

Away from home, the library can stay off the public internet: [a mesh VPN](docs/remote-access.md) such as
[Tailscale](https://tailscale.com) lets only your own devices reach it.

## Start using it

Back up both your calibre library and `app.db` before pointing this fork at an existing installation. Clone the repository and follow the upstream [manual installation guide](https://github.com/janeczku/calibre-web/wiki/Manual-installation):

```sh
git clone https://github.com/avikalpa/calibre-web-ng.git
cd calibre-web-ng
```

Calibre-Web's [installation notes](https://github.com/janeczku/calibre-web#installation) and [wiki](https://github.com/janeczku/calibre-web/wiki) cover prerequisites, Google Drive, LDAP/OAuth, Kobo sync, and troubleshooting; for unattended Linux updates, see the [updater and systemd examples](scripts/README.md).

## Connect a reader

1. Install [this copy of Ink Away](https://github.com/avikalpa/ink-away.koplugin) on your KOReader device; the original plugin cannot talk to this library.
2. Point it at your library over HTTPS and sign in with your library username and password; the server issues one revocable token per reader behind the scenes, so a lost one can be shut out alone. As a shortcut when typing on e-ink is painful, you can generate `calibre-connect.txt`, copy it to the reader, and tap Connect; the plugin signs in and deletes the file.
3. Turn on **Ink on book pages** under *What to sync* on each reader if you want page annotations synced alongside notebooks, book notes, dictionary lookups, and Vocabulary Builder words; see [docs/ink-sync.md](docs/ink-sync.md).

## What has been tested

- **Automated tests:** The ink server and sync engine pass automated tests, and the Anki integration passes tests against Anki 26.11's own server and Python and Rust clients (library sign-in, wrong-password rejection, password changes revoking old keys, full and media syncs, and download-only copies of a real AnkiWeb account without changing it).
- **By hand on a live library:** Ink drawn on an Android phone synced to a Linux desktop reader for an EPUB (following nearby text) and a PDF (fixed in place) with no errors; a Kobo Libra Colour connected via `calibre-connect.txt` and synced without errors; and on 2 January 2027, dictionary lookups passed between a laptop, an Android phone, and a Kobo Libra Colour.
- **Not yet tested by hand:** Syncing ink from Linux to Android, ink drawn on the Kobo arriving on another reader, and two readers editing the same book while one is offline.

## Sibling repositories

- [ink-away.koplugin](https://github.com/avikalpa/ink-away.koplugin) is the reader side: the KOReader plugin that captures and syncs handwriting, lookups, and Vocabulary Builder words with this library.
- [kobo-agent-skill](https://github.com/avikalpa/kobo-agent-skill) sets up a Kobo for you, including tested instructions for keeping Tailscale off at home and stopping it when Wi-Fi drops.

## Provenance

Forked from Calibre-Web commit `336f41824cf8b94f791254f68ca33683c0993f8e`, and separate from [Calibre-Web NextGen](https://github.com/new-usemame/Calibre-Web-NextGen). I maintain this for my own library; issues and pull requests are welcome, though I may be slow, and changes that belong upstream are better sent upstream.

## Licence

Calibre-Web is the work of [janeczku](https://github.com/janeczku/calibre-web) and its [contributors](https://github.com/janeczku/calibre-web/graphs/contributors), and descends from [mutschler/calibreserver](https://github.com/mutschler/calibreserver); this fork keeps their copyright notices and the **GPL-3.0** licence ([`LICENSE`](LICENSE)). Bundled fonts, [Instrument Sans](https://fonts.google.com/specimen/Instrument+Sans) and [Newsreader](https://fonts.google.com/specimen/Newsreader), are under the **SIL Open Font License 1.1**; their notices sit beside the font files and must travel with them. The screenshot shows a demonstration library of Project Gutenberg books.
