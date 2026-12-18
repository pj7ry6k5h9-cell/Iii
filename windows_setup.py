"""Install a self-contained Windows build using the verified embedded runtime."""
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import install


def deploy(target, runtime):
    target = target.resolve()
    if target == ROOT:
        raise ValueError("Choose a different installation folder.")
    if target.exists() and any(target.iterdir()) and not (target / "app.py").is_file():
        raise ValueError("Choose an empty directory or an existing NovelOS folder.")
    launcher = target / "NovelOS.bat"
    if launcher.exists() and not launcher.read_bytes().startswith(b"@rem NovelOS managed launcher"):
        raise ValueError("NovelOS.bat already exists. Please keep the original file safe.")
    # Test the actual interpreter and SQLite before replacing any program files.
    subprocess.run([str(runtime / "python.exe"), "-c",
                    "import sqlite3, ssl, webbrowser, http.server, getpass, argparse; "
                    "sqlite3.connect(':memory:').execute('SELECT 1')"], check=True)
    install.install(target)
    binary = target / ("runtime-" + uuid.uuid4().hex)
    shutil.copytree(runtime, binary)
    with (binary / "python313._pth").open("a", encoding="ascii") as paths:
        paths.write("\n..\n")
    exe = binary / "python.exe"
    subprocess.run([str(exe), "-c", "import app; assert app.ROOT == __import__('pathlib').Path.cwd()"],
                   cwd=target, check=True)
    temp = binary / "launcher.tmp"
    temp.write_text(f'''@rem NovelOS managed launcher
@echo off
setlocal
cd /d "%~dp0"
choice /C 12 /N /M "1. Start locally without AI   2. Configure AI / password [1,2]: "
if errorlevel 3 exit /b 1
if errorlevel 2 (
  "{binary.name}\\python.exe" run_safe.py
) else (
  set "NOVELOS_API_KEY="
  "{binary.name}\\python.exe" -c "import runpy,threading,webbrowser; threading.Timer(1.5,webbrowser.open,args=['http://127.0.0.1:8765']).start(); runpy.run_module('app',run_name='__main__')"
)
pause
''', encoding="ascii", newline="\r\n")
    os.replace(temp, launcher)
    return launcher


if __name__ == "__main__":
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 8765)) == 0:
            raise SystemExit("Port 8765 is busy. Close NovelOS first.")
    default = Path(os.environ["LOCALAPPDATA"]) / "NovelOS"
    print("New install: press Enter. Upgrade: enter the folder containing novelos.db.")
    answer = input(f"Destination [{default}]: ").strip().strip('"')
    launcher = deploy(Path(answer) if answer else default, Path(sys.argv[1]))
    print("Installed:", launcher)
    os.startfile(str(launcher))
