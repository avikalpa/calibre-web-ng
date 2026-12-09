#!/usr/bin/env python3
"""Install the Calibre-Web NG provider into an unmodified Ink Away 4.7.0."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ORIGINAL = {
    'ink/sync/providers.lua': '1bcb71116f341d3759f1b3b02923e8ad9f03330698d37eff7a1ed1aae12859af',
    'ink/sync/manager.lua': 'd75d07ef5f88aebe48fb0ac9783fc1be40887685c58042cd73d519e065c41797',
    'ink/view/sync.lua': '018911869768e34b59e805c933a3ae2711bd955e470a8126ef4de8e2533685d4',
    'ink/l10n/ink-away.pot': '61099624d86c2b6a0846075725536cad0da53d46d124bf0e43a4264061f0aac3',
}
FILES = list(ORIGINAL)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def install(plugin, backups):
    plugin = plugin.resolve(strict=True)
    meta = (plugin / '_meta.lua').read_text()
    if 'version = "4.7.0"' not in meta:
        raise RuntimeError('This patch supports only Ink Away 4.7.0')
    target = plugin / 'ink/sync/providers/calibre.lua'
    if target.exists() or target.is_symlink():
        raise RuntimeError('A Calibre provider already exists; inspect it before updating')
    originals = {name: digest(plugin / name) for name in FILES}
    if originals != ORIGINAL:
        raise RuntimeError('Ink Away files do not match the original 4.7.0 release')
    backups.mkdir(mode=0o700, parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix='ink-away-patch-') as temp:
        stage = Path(temp)
        for name in FILES:
            (stage / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(plugin / name, stage / name)
            (backups / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(plugin / name, backups / name)
        subprocess.run(['patch', '--batch', '-p1', '-i', str(HERE / 'ink-away-4.7.0.patch')],
                       cwd=stage, check=True, capture_output=True)
        if any(digest(plugin / name) != old for name, old in originals.items()):
            raise RuntimeError('Ink Away changed during preparation')
        installed = []
        try:
            for name in FILES:
                shutil.copy2(stage / name, plugin / name)
                installed.append(name)
            shutil.copy2(HERE / 'calibre.lua', target)
        except BaseException:
            for name in installed:
                shutil.copy2(backups / name, plugin / name)
            target.unlink(missing_ok=True)
            raise
    print('Provider installed; restart KOReader. Backups:', backups)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('plugin', type=Path)
    p.add_argument('--backup-dir', type=Path, required=True)
    a = p.parse_args()
    install(a.plugin, a.backup_dir)


if __name__ == '__main__':
    main()
