"""Interactive, local-only start. No secrets written to disk."""
import getpass
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
import webbrowser
import threading

if sys.version_info < (3, 10):
    raise SystemExit("Python 3.10+ required.")
root = Path(__file__).resolve().parent
db = root / "novelos.db"
if db.exists():
    backups = root / "backups"
    backups.mkdir(exist_ok=True)
    target = backups / ("novelos-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".db")
    with sqlite3.connect(db) as source, sqlite3.connect(target) as dest:
        source.backup(dest)
    print("Database backup created:", target)
password = getpass.getpass("Optional NovelOS access password (required for mobile; blank = local only): ")
if password:
    if len(password) < 12 or not password.isascii():
        raise SystemExit("Use at least 12 ASCII characters.")
    os.environ["NOVELOS_ACCESS_PASSWORD"] = password
key = getpass.getpass("Optional API key (blank = AI disabled): ")
if key:
    os.environ["NOVELOS_API_KEY"] = key
    model = input("Model [gpt-4o-mini]: ").strip()
    os.environ["NOVELOS_MODEL"] = model or "gpt-4o-mini"
    endpoint = input("Trusted HTTPS API endpoint [OpenAI default]: ").strip()
    if endpoint:
        if not endpoint.startswith("https://"):
            raise SystemExit("HTTPS required")
        os.environ["NOVELOS_API_URL"] = endpoint
else:
    os.environ.pop("NOVELOS_API_KEY", None)
import app
app.init()
server = app.ThreadingHTTPServer(("127.0.0.1", 8765), app.App)
print("NovelOS: http://127.0.0.1:8765")
threading.Timer(.5, lambda: webbrowser.open("http://127.0.0.1:8765")).start()
try:
    server.serve_forever()
except KeyboardInterrupt:
    pass
finally:
    server.server_close()
