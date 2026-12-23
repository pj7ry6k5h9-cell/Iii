import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import install


class InstallationTest(unittest.TestCase):
    def test_upgrade_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            release = Path(tmp) / "release"
            release.mkdir()
            for name in install.FILES:
                shutil.copyfile(install.SOURCE / name, release / name)
            root = Path(tmp) / "NovelOS"
            self.assertTrue(install.install(root, release).is_file())
            protected = ["novelos.db", "ai_config.bat", "backups/old.db"]
            (root / "backups").mkdir()
            for name in protected:
                (root / name).write_bytes(b"preserve")
            (root / "app.py").write_text("# novelos.db old", encoding="utf-8")
            replace = install.os.replace

            def fail_second(src, dst):
                if dst.name == "index.html":
                    raise OSError("busy")
                replace(src, dst)

            with patch("install.os.replace", side_effect=fail_second), self.assertRaises(OSError):
                install.install(root, release)
            self.assertEqual((root / "app.py").read_bytes(), b"# novelos.db old")
            install.install(root, release)
            self.assertEqual((root / "app.py").read_bytes(), (install.SOURCE / "app.py").read_bytes())
            for name in protected:
                self.assertEqual((root / name).read_bytes(), b"preserve")
