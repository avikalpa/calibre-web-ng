#!/usr/bin/env python3
"""Stage and activate a tested Calibre-Web NG release without resetting the live tree.

Run as root via a service manager. Configuration is supplied as arguments so that
this file contains no host-specific paths or credentials. A failed stage is kept
for inspection; existing installations and library files are never removed.
"""
import argparse
import fcntl
import hashlib
import os
from pathlib import Path
import pwd
import shutil
import sqlite3
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request


def run(args, **kwargs):
    kwargs.setdefault('check', True)
    return subprocess.run([str(x) for x in args], **kwargs)


def output(args, **kwargs):
    return subprocess.check_output([str(x) for x in args], **kwargs).strip()


def as_user(user, *args, **kwargs):
    return run(['runuser', '-u', user, '--', *map(str, args)], **kwargs)


def git_output(user, directory, *args):
    return output(['runuser', '-u', user, '--', 'git', '-C', directory, *args])


def snapshot_changes(user, active):
    """Fingerprint modifications without recording contents in logs."""
    changed = git_output(user, active, 'diff', '--name-only', '-z', 'HEAD').split(b'\0')
    extra = git_output(user, active, 'ls-files', '--others', '--exclude-standard', '-z').split(b'\0')
    result = {}
    for raw in changed + extra:
        if not raw:
            continue
        path = os.fsdecode(raw)
        target = active / path
        if target.is_symlink() or not target.is_file():
            raise RuntimeError('modified path is not a regular file: ' + path)
        result[path] = hashlib.sha256(target.read_bytes()).hexdigest()
    return result


def verify_adoption(user, stage, changes, baseline):
    """Allow first migration only if each local change is in the approved baseline."""
    if changes and not baseline:
        raise RuntimeError('live checkout has local modifications; no adoption baseline supplied')
    for path, digest in changes.items():
        data = subprocess.check_output(['runuser', '-u', user, '--', 'git', '-C', str(stage),
                                        'show', baseline + ':' + path])
        if hashlib.sha256(data).hexdigest() != digest:
            raise RuntimeError('live customization differs from baseline: ' + path)



def reject_schema_changes(user, stage, old_head, new_head):
    """Hold potentially migrating updates for explicit database review."""
    changed = git_output(user, stage, 'diff', '--name-only', old_head, new_head).decode().splitlines()
    protected = {'cps/ub.py', 'cps/config_sql.py', 'cps/db.py'}
    if any(path in protected or '/migrations/' in path.lower() for path in changed):
        raise RuntimeError('database or migration code changed; review this update manually')
    patch = git_output(user, stage, 'diff', '--unified=0', old_head, new_head, '--', 'cps').decode('utf-8', 'replace')
    import re
    for line in patch.splitlines():
        if line.startswith('+') and not line.startswith('+++') and re.search(
                r'(?i)\b(alter\s+table|drop\s+table|create\s+table|migrate_database|_migrate_table)\b', line):
            raise RuntimeError('possible database migration in update; review it manually')

def backup_database(path, destination):
    if not path.is_file() or path.is_symlink():
        raise RuntimeError('database is missing or is a symlink: ' + str(path))
    src = sqlite3.connect('file:' + urllib.parse.quote(str(path), safe='/') + '?mode=ro', uri=True)
    try:
        dest = sqlite3.connect(destination)
        try:
            src.backup(dest)
            if dest.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise RuntimeError('database backup failed its integrity check')
        finally:
            dest.close()
    finally:
        src.close()
    os.chmod(destination, 0o600)


def health(url, expected, timeout):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != 'http' or parsed.hostname not in ('127.0.0.1', 'localhost', '::1'):
        raise ValueError('health URL must be local HTTP')
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=3) as response:
                if response.status == 200 and expected in response.read(512 * 1024).decode('utf-8', 'replace'):
                    return
        except Exception:
            pass
        time.sleep(1)
    raise RuntimeError('health check failed')


def replace_link(link, target):
    temporary = link.with_name('.' + link.name + '.next-' + str(os.getpid()))
    temporary.symlink_to(target)
    try:
        os.replace(temporary, link)
    finally:
        temporary.unlink(missing_ok=True)


def update(args):
    active, releases = Path(args.active), Path(args.releases)
    if not active.is_symlink():
        raise RuntimeError('active installation must be a symlink to a release directory')
    old = active.resolve(strict=True)
    before = snapshot_changes(args.user, old)
    releases.mkdir(parents=True, exist_ok=True)
    identity = pwd.getpwnam(args.user)
    stage = Path(tempfile.mkdtemp(prefix='release-', dir=releases))
    os.chown(stage, identity.pw_uid, identity.pw_gid)
    try:
        as_user(args.user, 'git', 'clone', '--branch', args.branch, '--single-branch', args.repo, stage)
        verify_adoption(args.user, stage, before, args.adopt_baseline)
        old_head = git_output(args.user, old, 'rev-parse', 'HEAD')
        new_head = git_output(args.user, stage, 'rev-parse', 'HEAD')
        if old_head == new_head and not before:
            print('Already at', new_head.decode(), flush=True)
            shutil.rmtree(stage)
            return
        # The source checkout must descend from the old code, even on first adoption.
        as_user(args.user, 'git', '-C', stage, 'merge-base', '--is-ancestor', old_head.decode(), new_head.decode())
        if args.reviewed_schema_revision != new_head.decode():
            reject_schema_changes(args.user, stage, old_head.decode(), new_head.decode())
        else:
            print('Database changes explicitly reviewed for this exact revision', flush=True)
        as_user(args.user, args.uv, 'venv', '--python', old / '.venv/bin/python', stage / '.venv', cwd=stage)
        # Keep every installed distribution pinned. A conflict with new requirements
        # stops the update rather than silently upgrading unrelated packages.
        import re
        frozen = output(['runuser', '-u', args.user, '--', args.uv, 'pip', 'freeze', '--python', old / '.venv/bin/python'], cwd=stage).decode()
        pins = [line.strip() for line in frozen.splitlines() if line.strip() and not line.startswith('#')]
        if any(not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*==[^\s;]+', line) for line in pins):
            raise RuntimeError('installed packages include non-pinnable requirements; update manually')
        constraints = stage / '.update-constraints.txt'
        constraints.write_text('\n'.join(pins) + '\n')
        os.chown(constraints, identity.pw_uid, identity.pw_gid)
        packages = [line.split('==', 1)[0] for line in pins]
        as_user(args.user, args.uv, 'pip', 'install', '--python', stage / '.venv/bin/python',
                '--constraint', constraints, '-r', stage / 'requirements.txt', *packages, cwd=stage)
        constraints.unlink()
        as_user(args.user, args.uv, 'pip', 'check', '--python', stage / '.venv/bin/python', cwd=stage)
        as_user(args.user, stage / '.venv/bin/python', '-m', 'compileall', '-q', stage / 'cps')
        as_user(args.user, stage / '.venv/bin/python', '-m', 'unittest', 'discover', '-s',
                stage / 'tests/local', '-v', cwd=stage)
        if active.resolve(strict=True) != old or snapshot_changes(args.user, old) != before:
            raise RuntimeError('live checkout changed while staging')
        if args.stage_only:
            print('Stage verified at', stage, 'revision', new_head.decode(), flush=True)
            return
        # Backups are private, timestamped, and never deleted by this updater.
        backup = Path(args.backups) / ('before-' + time.strftime('%Y%m%d-%H%M%S') + '-' + new_head.decode()[:8])
        backup.mkdir(parents=True, mode=0o700)
        os.chmod(backup, 0o700)
        run(['systemctl', 'stop', args.service])
        switched = False
        try:
            databases = args.database + [db for db in args.optional_database if Path(db).exists() or Path(db).is_symlink()]
            for index, db in enumerate(databases):
                backup_database(Path(db), backup / (str(index) + '-' + Path(db).name))
            if active.resolve(strict=True) != old or snapshot_changes(args.user, old) != before:
                raise RuntimeError('live checkout changed before activation')
            replace_link(active, stage)
            switched = True
            run(['systemctl', 'start', args.service])
            run(['systemctl', 'is-active', '--quiet', args.service])
            health(args.health_url, args.health_text, args.health_timeout)
        except Exception:
            if switched:
                run(['systemctl', 'stop', args.service], check=False)
                replace_link(active, old)
            run(['systemctl', 'start', args.service], check=False)
            # Never overwrite a database automatically: a failed new version may
            # already have written to it. Retain backups for a deliberate recovery.
            raise
        print('Activated', new_head.decode(), 'backup', backup, flush=True)
    except Exception:
        print('Staged release retained at', stage, flush=True)
        raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('repo', 'branch', 'active', 'releases', 'backups', 'user', 'service', 'uv', 'health-url', 'health-text'):
        p.add_argument('--' + name, required=True)
    p.add_argument('--database', action='append', default=[])
    p.add_argument('--optional-database', action='append', default=[])
    p.add_argument('--reviewed-schema-revision', help='manually reviewed exact commit allowed to change database code')
    p.add_argument('--adopt-baseline')
    p.add_argument('--stage-only', action='store_true')
    p.add_argument('--health-timeout', type=int, default=30)
    p.add_argument('--lock', default='/run/lock/calibre-web-ng-update.lock')
    args = p.parse_args()
    if not args.database:
        p.error('at least one --database is required')
    with open(args.lock, 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        update(args)


if __name__ == '__main__':
    main()
