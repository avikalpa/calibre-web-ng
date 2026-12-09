# Calibre-Web NG

[Calibre-Web](https://github.com/janeczku/calibre-web) is workhorse software for serving a calibre
library, and it looks like an admin panel. It also drops a book from a shelf you curated by hand
the moment you archive it. This is my personal fork: a calmer, warmer library, metadata search
that will not overwrite your edition's cover, and shelves that stay the way you arranged them.

![The library home page](docs/screenshots/library.png)

## What's different here

- **A warmer interface.** Revised theme, typography and library layout, set in Instrument Sans and
  Newsreader.
- **Work-level metadata search against Open Library.** Search for a work by title or author
  without treating an arbitrary edition as the exact book you own. Work-level results leave
  edition-specific fields such as cover and publisher untouched.
- **Archived books stay on their shelves.** A book you explicitly placed on a shelf stays visible
  there after you archive it, instead of disappearing from a collection you curated.
- **Optional Ink Away sync.** The [Ink Away integration](integrations/ink-away/README.md) keeps
  handwritten book ink and notebooks in a private database on your own Calibre-Web NG server, so
  calibre plus this server can be the whole stack: no separate sync service or cloud account.
  See [Handwriting across your readers](#handwriting-across-your-readers).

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
  exactly), with no conflicts or errors. Not yet tried by hand: the opposite direction, two readers
  editing the same book while one is offline, and a Kobo. A Kobo runs the same plugin, so it should
  behave the same, but that is an expectation and not a result.

## Your library from anywhere, without exposing it

A library you host yourself is private by default, which also means it is unreachable once you
leave the house. You do not have to put it on the public internet to fix that. A mesh VPN such as
[Tailscale](https://tailscale.com) gives your own devices (phone, laptop, tablet, and in time an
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
e-reader is harder (a Kobo needs a community add-on and a firmware-matched install), and the
tradeoffs are written up in the [Kobo guidance](https://github.com/avikalpa/kobo-agent-skill).
This fork has not yet been tested on a Kobo.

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
1.1**; their notices sit beside the font files and must travel with them.
