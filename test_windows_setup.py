import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import windows_setup


class WindowsSetupTest(unittest.TestCase):
    def test_install_and_upgrade(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dest = root / "NovelOS 小说"
            if os.getenv("NOVELOS_TEST_RUNTIME"):
                runtime = Path(os.environ["NOVELOS_TEST_RUNTIME"])
            elif os.name != 'nt':
                runtime = root / "runtime"
                runtime.mkdir()
                wrapper = runtime / "python.exe"
                wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
                wrapper.chmod(0o700)
            else:
                self.skipTest("Requires the Windows embedded distribution")
            launcher = windows_setup.deploy(dest, runtime)
            self.assertIn("run_safe.py", launcher.read_text(encoding="ascii"))
            self.assertFalse((dest / "novelos.db").exists())
            exe = next(dest.glob("runtime-*/python.exe"))
            subprocess.run([str(exe), "-c", "import app; app.init(); "
                            "c=app.db(); c.execute(\"INSERT INTO books(title) VALUES('sample')\"); "
                            "c.commit(); c.close()"], check=True, cwd=dest)
            original = (dest / "novelos.db").read_bytes()
            windows_setup.deploy(dest, runtime)
            self.assertEqual(original, (dest / "novelos.db").read_bytes())
            self.assertTrue(launcher.is_file())
