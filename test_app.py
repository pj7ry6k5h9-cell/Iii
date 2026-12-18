import json
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent

class NovelOSSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        for name in ("app.py", "index.html"):
            (cls.root / name).write_bytes((ROOT / name).read_bytes())
        cls.proc = subprocess.Popen([sys.executable, "app.py"], cwd=cls.root,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        for _ in range(50):
            try:
                cls.request("GET", "/api/health")
                return
            except Exception:
                time.sleep(.1)
        raise RuntimeError("service did not start")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=5)
        cls.tmp.cleanup()

    @staticmethod
    def request(method, path, data=None):
        raw = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request("http://127.0.0.1:8765" + path, data=raw,
            method=method, headers={"Content-Type":"application/json"})
        try:
            with urllib.request.urlopen(req, timeout=2) as resp:
                return resp.status, json.load(resp)
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read())

    def test_health(self):
        self.assertTrue(self.request("GET","/api/health")[1]["ok"])

    def test_write_review_and_safe_publish(self):
        self.assertEqual(self.request("POST","/api/books",{"title":"测试小说"})[0],200)
        book = self.request("GET","/api/state")[1]["books"][0]
        self.assertEqual(self.request("POST","/api/chapters",{
            "book_id":book["id"],"number":1,"title":"测试章","body":"测试正文"})[0],200)
        chapter = self.request("GET","/api/state")[1]["chapters"][0]
        self.assertEqual(self.request("POST","/api/chapters",{
            "book_id":book["id"],"number":1,"title":"误覆盖","body":"其他内容"})[0],400)
        self.assertEqual(self.request("POST","/api/review",{"id":chapter["id"]})[0],200)
        self.assertEqual(self.request("GET","/api/state")[1]["chapters"][0]["status"],"needs_revision")
        self.assertEqual(self.request("POST","/api/status",{"id":chapter["id"],"status":"published"})[0],400)
        self.assertEqual(self.request("POST","/api/status",{
            "id":chapter["id"],"status":"published","confirmed":True})[0],200)

if __name__ == "__main__":
    unittest.main()

