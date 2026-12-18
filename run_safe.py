"""Interactive, local-only start. No secrets written to disk."""
import getpass
import os
import sys
import webbrowser
import threading

if sys.version_info < (3, 10):
    raise SystemExit("Python 3.10+ required.")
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
    extras = input("Additional models on same endpoint (comma separated, optional): ").strip()
    if extras:
        os.environ["NOVELOS_MODELS"] = extras
    endpoint = input("Trusted HTTPS API endpoint [OpenAI default]: ").strip()
    if endpoint:
        if not endpoint.startswith("https://"):
            raise SystemExit("HTTPS required")
        os.environ["NOVELOS_API_URL"] = endpoint
else:
    os.environ.pop("NOVELOS_API_KEY", None)
import app
app.startup()
server = app.ThreadingHTTPServer(("127.0.0.1", 8765), app.App)
print("NovelOS: http://127.0.0.1:8765")
threading.Timer(.5, lambda: webbrowser.open("http://127.0.0.1:8765")).start()
try:
    server.serve_forever()
except KeyboardInterrupt:
    pass
finally:
    server.server_close()
