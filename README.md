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
  handwritten book ink and notebooks in a private database on your own Calibre-Web NG server.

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
