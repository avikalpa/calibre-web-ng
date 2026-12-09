"""Local end-to-end test; requires Flask and the KOReader Flatpak."""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from werkzeug.serving import make_server
from flask import Flask

root = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('ink_api_test', root / 'tests/local/test_ink_sync_api.py')
test = importlib.util.module_from_spec(spec); spec.loader.exec_module(test)
test.InkSyncApiTests.setUpClass()
api = test.InkSyncApiTests.api
storemod = test.InkSyncApiTests.storemod
plugin = Path.home() / '.var/app/rocks.koreader.KOReader/config/koreader/plugins/ink-away.koplugin'
with tempfile.TemporaryDirectory() as directory:
    db = storemod.Store(Path(directory) / 'sync.db')
    api.store = lambda: db
    app = Flask(__name__); app.register_blueprint(api.ink_sync)
    server = make_server('127.0.0.1', 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        env = dict(os.environ, INK_TEST_BASE='http://127.0.0.1:' + str(server.server_port),
                   INK_TEST_TOKEN=db.add_token(3, 'one'), INK_TEST_TOKEN_2=db.add_token(3, 'two'),
                   INK_TEST_OTHER=db.add_token(4, 'other'), INK_TEST_WORK=directory,
                   INK_TEST_UPSTREAM=str(root.parent / 'ink-away-upstream'))
        subprocess.run(['flatpak', 'run', '--command=sh', 'rocks.koreader.KOReader', '-c',
                        'cd /app/lib/koreader && ./luajit "$1" "$2" "$3"', 'sh',
                        str(root / 'integrations/ink-away/test-roundtrip.lua'), str(plugin),
                        str(root / 'integrations/ink-away/calibre.lua')], env=env, check=True)
    finally:
        server.shutdown(); thread.join()
