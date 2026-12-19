"""Anki sync for library users.

The library runs Anki's own sync server (from the `anki` Python package, the
same code AnkiWeb's protocol is defined by), so Anki desktop, AnkiDroid and
KOReader's Ink Away can use the library instead of, or as well as, AnkiWeb:

- Each user turns it on from their profile ("Anki"), and gets a sync password
  to type into Anki's "self-hosted sync server" setting. Only a hash is kept.
- The server is a child process of Calibre-Web, restarted when users change.
  It listens on 127.0.0.1:27701 (ANKI_SYNC_HOST / ANKI_SYNC_PORT); clients
  reach it at https://<library>/anki/, through the proxy below or through a
  web server routing /anki/ to it directly (better for large collections).
- A user may connect their AnkiWeb account: the library keeps a copy of the
  AnkiWeb collection up to date once a day and writes dated backups, and can
  move that collection onto this server in one step.

The work that talks to Anki runs in anki_worker.py, in its own process.
"""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from flask import Blueprint, Response, abort, flash, redirect, request, send_file, url_for
from flask_babel import gettext as _

from . import logger, ub
from .anki_store import Store
from .cw_login import current_user
from .render_template import render_title_template
from .usermanagement import user_login_required

log = logger.create()

anki = Blueprint('anki', __name__)

HOST = os.environ.get('ANKI_SYNC_HOST', '127.0.0.1')
PORT = int(os.environ.get('ANKI_SYNC_PORT', '27701'))
BACKUP_EVERY = 24 * 3600
PROXY_TIMEOUT = 600


def available():
    try:
        import anki.syncserver  # noqa: F401
        return True
    except Exception:
        return False


def store():
    if not ub.app_DB_path:
        abort(503)
    return Store(Path(ub.app_DB_path).parent / 'anki')


def _worker(job, *args, stdin=None, timeout=600):
    """Run an anki_worker job; returns its JSON reply. Under gevent the wait
    lets other requests through."""
    sp = subprocess
    if threading.current_thread() is threading.main_thread():
        try:   # (the web server's own loop: let other requests run meanwhile)
            from gevent import subprocess as sp
        except ImportError:
            pass
    cmd = [sys.executable, '-m', 'cps.anki_worker', job, '--root', str(store().root)] + list(args)
    cwd = str(Path(__file__).resolve().parent.parent)
    env = dict(os.environ, ANKI_SYNC_PORT=str(PORT))
    try:
        p = sp.run(cmd, input=stdin, capture_output=True, text=True, timeout=timeout, cwd=cwd, env=env)
    except sp.TimeoutExpired:
        return {'ok': False, 'error': 'This took too long. Try again later.'}
    try:
        return json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        log.error('anki worker %s failed: %s', job, p.stderr[-2000:])
        return {'ok': False, 'error': 'Something went wrong; see the log.'}


# --- the sync server ---------------------------------------------------------

class Server:
    """Anki's sync server as a child process, restarted when its users change,
    plus the daily backups."""

    def __init__(self):
        self.proc = None
        self.users = None
        self.lock = threading.Lock()
        self.thread = None
        self.root = None

    def start(self, root):
        self.root = Path(root)
        if self.thread:
            return
        self.thread = threading.Thread(target=self._loop, name='anki-sync', daemon=True)
        self.thread.start()

    def restart(self):
        with self.lock:
            self._ensure(force=True)

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def _ensure(self, force=False):
        users = Store(self.root).server_users()
        if not force and users == self.users and (self.running() or not users):
            return
        if self.running():
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None
        self.users = users
        if not users:
            return
        env = {k: v for k, v in os.environ.items() if not k.startswith('SYNC_USER')}
        env.update(SYNC_BASE=str(self.root / 'server'), SYNC_HOST=HOST, SYNC_PORT=str(PORT),
                   PASSWORDS_HASHED='1')
        for i, (name, pw_hash) in enumerate(users, 1):
            env['SYNC_USER{}'.format(i)] = '{}:{}'.format(name, pw_hash)
        (self.root / 'server').mkdir(parents=True, exist_ok=True)
        logf = open(self.root / 'server.log', 'ab')
        self.proc = subprocess.Popen([sys.executable, '-m', 'anki.syncserver'], env=env,
                                     stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        logf.close()
        log.info('Anki sync server started on %s:%s for %d user(s)', HOST, PORT, len(users))

    def _loop(self):
        last_backup = 0
        while True:
            try:
                with self.lock:
                    self._ensure()
                if time.time() - last_backup > BACKUP_EVERY:
                    last_backup = time.time()
                    self._backup_all()
            except Exception as err:   # never let the thread die
                log.error('Anki sync: %s', err)
            time.sleep(30)

    def _backup_all(self):
        cmd = [sys.executable, '-m', 'cps.anki_worker', 'backup-all', '--root', str(self.root)]
        cwd = str(Path(__file__).resolve().parent.parent)
        env = dict(os.environ, ANKI_SYNC_PORT=str(PORT))
        p = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd, env=env, timeout=6 * 3600)
        log.info('Anki backups: %s', (p.stdout or p.stderr).strip()[-500:])


server = Server()


def start():
    """Called once at start-up: runs the sync server if anyone uses it."""
    if not available() or not ub.app_DB_path:
        return
    server.start(Path(ub.app_DB_path).parent / 'anki')


# --- the proxy -----------------------------------------------------------------
# Anki clients address the server as https://<library>/anki/ and post to
# sync/... and msync/... below it. These pass through unchanged.

HOP = {'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te', 'trailers',
       'transfer-encoding', 'upgrade', 'host', 'content-length'}


@anki.route('/anki/<any(sync, msync):kind>/<path:rest>', methods=['GET', 'POST'])
def proxy(kind, rest):
    import requests
    if not server.running():
        abort(503)
    url = 'http://127.0.0.1:{}/{}/{}'.format(PORT, kind, rest)
    headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP}
    headers['X-Forwarded-For'] = request.remote_addr or ''
    try:
        upstream = requests.request(request.method, url, headers=headers, data=request.get_data(),
                                    params=request.args, stream=True, timeout=PROXY_TIMEOUT)
    except requests.RequestException:
        abort(502)
    out_headers = [(k, v) for k, v in upstream.raw.headers.items() if k.lower() not in HOP]
    return Response(upstream.iter_content(64 * 1024), status=upstream.status_code, headers=out_headers,
                    direct_passthrough=True)


# --- the page ------------------------------------------------------------------

def _page(password=None):
    s = store()
    row = s.get(current_user.id) or {}
    return render_title_template('anki.html', title=_('Anki'), page='anki', row=row,
                                 runs=s.runs(current_user.id), backups=s.backups(current_user.id),
                                 password=password, running=server.running(), available=available(),
                                 address=url_for('anki.page', _external=True).rsplit('/me/anki', 1)[0] + '/anki/')


@anki.route('/me/anki', methods=['GET'])
@user_login_required
def page():
    return _page()


@anki.route('/me/anki', methods=['POST'])
@user_login_required
def act():
    if not available():
        abort(503)
    s = store()
    uid, name = current_user.id, current_user.name
    what = request.form.get('action')
    if what == 'password':
        password = s.set_password(uid, name)
        server.restart()
        return _page(password=password)
    if what == 'disable':
        s.clear_password(uid)
        server.restart()
        flash(_('Syncing with this library is off. Your collection on it is kept.'), category='success')
    elif what == 'ankiweb':
        email = request.form.get('email', '').strip()
        pw = request.form.get('ankiweb_password', '')
        if not email or not pw:
            flash(_('Enter your AnkiWeb email and password.'), category='error')
        else:
            out = _worker('login', stdin='{}\n{}\n'.format(email, pw), timeout=120)
            if out.get('ok'):
                s.set_ankiweb(uid, name, email, out['hkey'], out.get('endpoint'))
                flash(_('Connected to AnkiWeb. The first backup starts now.'), category='success')
                threading.Thread(target=_worker, args=('backup', '--user', str(uid), '--source', 'ankiweb'),
                                 daemon=True).start()
            else:
                flash(_('AnkiWeb said: %(error)s', error=out.get('error')), category='error')
    elif what == 'ankiweb-off':
        s.clear_ankiweb(uid)
        flash(_('Disconnected from AnkiWeb. Your backups are kept.'), category='success')
    elif what == 'backup':
        out = _worker('backup', '--user', str(uid), timeout=3600)
        res = out.get('results', {})
        bad = [v.get('error') for v in res.values() if not v.get('ok')]
        if bad or not out.get('ok'):
            flash(_('Backup failed: %(error)s', error='; '.join(b for b in bad if b) or out.get('error')),
                  category='error')
        else:
            flash(_('Backed up.'), category='success')
    elif what == 'adopt':
        if request.form.get('confirm') != 'yes':
            flash(_('Tick the box to confirm.'), category='error')
        else:
            out = _worker('adopt', '--user', str(uid), timeout=3600)
            if out.get('ok'):
                flash(_('Your AnkiWeb collection (%(n)s cards) is now on this library. On each device, '
                        'choose this server and sync; when Anki asks, download from the server.', n=out['cards']),
                      category='success')
            else:
                flash(_('Could not copy: %(error)s', error=out.get('error')), category='error')
    return redirect(url_for('anki.page'))


@anki.route('/me/anki/backups/<name>')
@user_login_required
def download(name):
    s = store()
    if '/' in name or not name.endswith('.colpkg'):
        abort(404)
    path = s.backup_dir(current_user.id) / name
    if not path.is_file():
        abort(404)
    return send_file(str(path), as_attachment=True, download_name=name)


@anki.app_template_filter('anki_time')
def anki_time(stamp):
    return time.strftime('%Y-%m-%d %H:%M', time.localtime(stamp)) if stamp else ''
