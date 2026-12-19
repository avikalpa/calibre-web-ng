"""Authenticated Ink Away sync API backed by a private revisioned database."""
from functools import wraps
from pathlib import Path
from urllib.parse import unquote

from flask import Blueprint, Response, abort, g, jsonify, request

from . import ub
from .ink_sync_store import Store, Conflict, NotFound, QuotaExceeded, MAX_FILE

ink_sync = Blueprint('ink_sync', __name__, url_prefix='/api/ink-sync/v1')


def store():
    if not ub.app_DB_path:
        abort(503)
    return Store(Path(ub.app_DB_path).parent / 'ink-sync' / 'ink-sync.sqlite3')


def authenticated(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        header = request.headers.get('Authorization', '')
        if not header.startswith('Bearer '):
            abort(401)
        db = store()
        user_id = db.authenticate(header[7:])
        user = ub.session.query(ub.User).filter(ub.User.id == user_id).one_or_none() if user_id else None
        if not user or user.is_anonymous or not user.is_active:
            abort(401)
        g.ink_store = db
        g.ink_user = user
        return fn(*args, **kwargs)
    return wrapper


def request_path():
    value = request.headers.get('X-Ink-Path')
    if value is None:
        abort(400)
    return unquote(value)


@ink_sync.after_request
def no_cache(response):
    response.headers['Cache-Control'] = 'no-store'
    return response


@ink_sync.errorhandler(ValueError)
def invalid(_):
    return jsonify(error='invalid_request'), 400


@ink_sync.errorhandler(Conflict)
def conflict(_):
    return jsonify(error='revision_conflict'), 409


@ink_sync.errorhandler(NotFound)
def missing(_):
    return jsonify(error='not_found'), 404


@ink_sync.errorhandler(QuotaExceeded)
def quota(_):
    return jsonify(error='quota_exceeded'), 413


def check_login(username, password):
    from .library_login import check_login as check
    return check(username, password)


@ink_sync.route('/login', methods=['POST'])
def login():
    """Sign a reader in with the library username and password; answers with
    the token it then uses. Signing in again under the same device label
    replaces that device's old token."""
    body = request.get_json(silent=True) or {}
    username, password = body.get('username'), body.get('password')
    label = str(body.get('label') or 'reader').strip()[:80] or 'reader'
    if not isinstance(username, str) or not isinstance(password, str):
        return jsonify(error='invalid_request'), 400
    user = check_login(username, password)
    if not user or not getattr(user, 'is_active', True):
        return jsonify(error='invalid_login'), 401
    db = store()
    db.revoke_label(label, user.id)
    return jsonify(token=db.add_token(user.id, label), name=user.name)


@ink_sync.route('/account')
@authenticated
def account():
    return jsonify(id=str(g.ink_user.id), name=g.ink_user.name, email='')


@ink_sync.route('/files')
@authenticated
def listing():
    return jsonify(g.ink_store.listing(g.ink_user.id, unquote(request.headers['X-Ink-After']) if request.headers.get('X-Ink-After') else None, request.headers.get('X-Ink-Generation')))


@ink_sync.route('/file', methods=['GET'])
@authenticated
def download():
    data, meta = g.ink_store.download(g.ink_user.id, request_path(), request.headers.get('X-Ink-Revision'))
    response = Response(data, mimetype='application/octet-stream')
    response.headers['X-Ink-Revision'] = meta['rev']
    response.headers['X-Ink-Hash'] = meta['hash']
    response.headers['Cache-Control'] = 'no-store'
    return response


@ink_sync.route('/file', methods=['PUT'])
@authenticated
def upload():
    if request.content_length is None:
        abort(411)
    if request.content_length > MAX_FILE:
        abort(413)
    data = request.get_data(cache=False)
    if len(data) != request.content_length:
        abort(400)
    return jsonify(g.ink_store.put(g.ink_user.id, request_path(), data,
                                   request.headers.get('X-Ink-Expected') or None))


@ink_sync.route('/file', methods=['DELETE'])
@authenticated
def delete():
    g.ink_store.delete(g.ink_user.id, request_path(), request.headers.get('X-Ink-Expected'))
    return '', 204


@ink_sync.route('/history')
@authenticated
def history():
    return jsonify(revisions=g.ink_store.history(g.ink_user.id, request_path()))


@ink_sync.route('/restore', methods=['POST'])
@authenticated
def restore():
    revision = request.headers.get('X-Ink-Revision')
    if not revision or len(revision) > 64:
        abort(400)
    return jsonify(g.ink_store.restore(g.ink_user.id, request_path(), revision))


try:
    from . import limiter
except ImportError:   # (tests load this module on its own)
    limiter = None
if limiter:
    limiter.limit('10/minute', key_func=lambda: request.remote_addr or '')(login)
