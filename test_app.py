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
    def test_calendar(self):
        def post(path, **data):
            return self.request("POST", "/api/" + path, data)[0]

        def state():
            return self.request("GET", "/api/state")[1]

        post("books", title="更新测试")
        book = state()["books"][0]["id"]
        post("chapters", book_id=book, number=2, title="原稿", body="保留")
        plan = dict(book_id=book, day="2028-02-29", start=2, per_day=2, days=2, confirmed=True)
        for invalid in [dict(day="2027-02-29"), dict(days=0), dict(per_day=11),
                        dict(book_id=-1), dict(confirmed=False), dict(start=1.5)]:
            self.assertEqual(post("updates", **{**plan, **invalid}), 400)
        self.assertEqual(post("updates", **plan), 200)
        self.assertEqual(post("updates", **dict(plan, start=1)), 400)
        rows = state()["updates"]
        self.assertEqual([r["number"] for r in rows], [5, 4, 3, 2])
        self.assertEqual(rows[0]["day"], "2028-03-01")
        row = rows[-1]
        self.assertEqual(post("unschedule", **dict(row, book_id=-1, confirmed=True)), 400)
        self.assertEqual(post("unschedule", **row, confirmed=True), 200)
        self.assertEqual(post("unschedule", **row, confirmed=True), 400)
        self.assertEqual(len(state()["updates"]), 3)
        self.assertEqual(state()["chapters"][0]["body"], "保留")

    def test_metric_validation(self):
        self.request("POST", "/api/books", {"title": "运营"})
        book = self.request("GET", "/api/state")[1]["books"][0]
        data = dict(book_id=book["id"], day="2026-02-28", reads=20, followers=3, revenue=0.12)
        for invalid in [dict(day="2026-02-30"), dict(book_id=-1), dict(revenue="NaN"),
                        dict(revenue="Infinity"), dict(reads=-3)]:
            self.assertEqual(self.request("POST", "/api/metrics", {**data, **invalid})[0], 400)
        self.assertEqual(self.request("POST", "/api/metrics", data)[0], 200)
        self.assertEqual(self.request("POST", "/api/backup", {})[0], 200)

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

    def test_version_and_outline_conflicts(self):
        def post(path, **data):
            return self.request("POST", "/api/" + path, data)

        def latest(table):
            return self.request("GET", "/api/state")[1][table][0]

        post("books", title="历史测试")
        book = latest("books")["id"]
        self.assertEqual(post("outline", id=book, previous="", outline="主线")[0], 200)
        self.assertEqual(post("outline", id=book, previous="", outline="冲突")[0], 400)
        self.assertEqual(latest("books")["outline"], "主线")
        chapter = dict(book_id=book, number=1, title="开篇")
        post("chapters", **chapter, body="初稿")
        cid = latest("chapters")["id"]
        post("review", id=cid)
        chapter.update(replace=True, revision=1)
        self.assertEqual(post("chapters", **chapter, body="二稿")[0], 200)
        self.assertEqual(post("chapters", **chapter, body="过期")[0], 400)
        self.assertEqual(latest("chapters")["body"], "二稿")
        versions = post("history", id=cid)[1]["versions"]
        self.assertEqual([v["body"] for v in versions], ["初稿"])
        self.assertTrue(versions[0]["review"])
        post("status", id=cid, status="uploaded", confirmed=True)
        self.assertEqual(post("status", id=cid, status="queued")[0], 400)
        self.assertEqual(post("status", id=cid, status="published", confirmed=True)[0], 200)
        self.assertEqual(post("status", id=cid, status="draft")[0], 400)
        chapter.update(revision=2)
        self.assertEqual(post("chapters", **chapter, body="非法覆盖")[0], 400)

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

