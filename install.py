"""Offline per-user installer. Only replace application files from this release."""
import os
import shutil
import socket
import sys
import tempfile
from datetime import datetime
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
FILES = ("app.py", "index.html", "run_safe.py", "start_safe.bat", "README.md")


def install(target, source=SOURCE):
    target = target.resolve()
    if target == source.resolve():
        raise ValueError("Please run the installer from an extracted release folder.")
    if (source / "novelos.db").exists() and not (target / "novelos.db").exists():
        raise ValueError("Existing library detected. Run this installer from a clean release "
                         "and select your existing NovelOS folder to upgrade.")
    target.mkdir(parents=True, exist_ok=True)
    if any(target.iterdir()) and not all((target / name).is_file() for name in ("app.py", "index.html")):
        raise ValueError("Choose an empty folder or an existing NovelOS installation.")
    if any(target.iterdir()) and "novelos.db" not in (target / "app.py").read_text(encoding="utf-8"):
        raise ValueError("Unrecognized installation. No files changed.")
    for name in FILES:
        if not (source / name).is_file() or (target / name).is_symlink():
            raise ValueError("Invalid application file: " + name)
        if name.endswith(".py"):
            compile((source / name).read_bytes(), name, "exec")
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        stage = Path(tmp)
        for name in FILES:
            shutil.copyfile(source / name, stage / name)
        old = [name for name in FILES if (target / name).exists()]
        backup = target / "backups" / datetime.now().strftime("program-%Y%m%d-%H%M%S-%f")
        if old:
            backup.mkdir(parents=True)
            for name in old:
                shutil.copyfile(target / name, backup / name)
        changed = []
        try:
            for name in FILES:
                os.replace(stage / name, target / name)
                changed.append(name)
        except OSError:
            for name in reversed(changed):
                if name in old:
                    shutil.copyfile(backup / name, target / name)
                else:
                    (target / name).unlink()
            raise
    return target / "start_safe.bat"


if __name__ == "__main__":
    if sys.version_info < (3, 10):
        raise SystemExit("Python 3.10+ required.")
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 8765)) == 0:
            raise SystemExit("Stop NovelOS before upgrading.")
    default = Path(os.environ["LOCALAPPDATA"]) / "NovelOS"
    print("New installation: press Enter. Upgrade: enter the existing NovelOS folder.")
    folder = input(f"Destination [{default}]: ").strip().strip('"')
    launcher = install(Path(folder) if folder else default)
    print("Installed:", launcher)
    if input("Start NovelOS now? [Y/n] ").lower() in ("", "y"):
        os.startfile(str(launcher))
