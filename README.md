# Calibre-Web NG

A personal, public fork of [Calibre-Web](https://github.com/janeczku/calibre-web), kept for my own use and shared in case any of the small changes are useful to someone else. It is separate from [Calibre-Web NextGen](https://github.com/new-usemame/Calibre-Web-NextGen).

The fork starts from Calibre-Web commit `336f41824cf8b94f791254f68ca33683c0993f8e`, with the changes below. It uses a calibre library and Calibre-Web's application database. Back up your data before changing an existing installation.

## What's different here

- **A warmer interface.** Revised theme, typography and library layout. The theme uses Instrument Sans and Newsreader.
- **Work-level metadata search against Open Library.** Search for a work by title or author without treating an arbitrary edition as the exact book you own. Work-level results leave edition-specific fields such as cover and publisher untouched.
- **Archived books stay on their shelves.** If a book is explicitly placed on a shelf and later archived, it remains visible on that shelf rather than disappearing from a collection you curated.

An optional [Ink Away sync integration](integrations/ink-away/README.md) keeps handwritten book ink and notebooks in a private database on your own Calibre-Web NG server.

## Screenshot

![The library home page](docs/screenshots/library.png)

## Setup

For prerequisites, configuration and setup, start with Calibre-Web’s documentation:

- [Installation (pip, manual, Docker)](https://github.com/janeczku/calibre-web#installation)
- [Wiki](https://github.com/janeczku/calibre-web/wiki) for Google Drive, LDAP/OAuth, Kobo sync, and troubleshooting

To work with this fork, clone this repository and follow the upstream manual-installation guide for the checkout. The upstream PyPI package and container images install upstream Calibre-Web, not this fork:

```
git clone https://github.com/avikalpa/calibre-web-ng.git
cd calibre-web-ng
```

See the [manual installation guide](https://github.com/janeczku/calibre-web/wiki/Manual-installation) for the remaining steps.

For unattended updates of an existing Linux installation, see the [updater and systemd examples](scripts/README.md).

## Licence and credits

Calibre-Web is the work of [janeczku](https://github.com/janeczku/calibre-web) and its [contributors](https://github.com/janeczku/calibre-web/graphs/contributors), and itself descends from [mutschler/calibreserver](https://github.com/mutschler/calibreserver). This fork keeps their copyright notices and is distributed under the same **GPL-3.0** licence; see [`LICENSE`](LICENSE).

The bundled fonts — [Instrument Sans](https://fonts.google.com/specimen/Instrument+Sans) and [Newsreader](https://fonts.google.com/specimen/Newsreader) — are distributed under the **SIL Open Font License 1.1**. Their OFL notices are included alongside the font files and must travel with them in any redistribution.

## Scope

I maintain this for my own library. Issues and pull requests are welcome, but I may be slow, and changes that belong upstream are better sent upstream.
