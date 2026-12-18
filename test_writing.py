import gc
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app


class WritingTest(unittest.TestCase):
    @patch("app.ask")
    def test_memory_scope_and_review(self, ask):
        with app.db() as c:
            c.execute("INSERT INTO books(title) VALUES('另一本')")
            for book, start, end, note, archived in [
                (1, 2, 3, "铜钥匙", False), (2, 1, None, "其他作品", False),
                (1, 4, None, "未来设定", False), (1, 1, None, "旧线索", True)
            ]:
                app.save_memory(c, dict(book_id=book, kind="伏笔", start=start,
                                        end=end, note=note, archived=archived))
            self.assertEqual(app.memory_context(c, 1, 1), "无")
            self.assertIn("待回收", app.memory_context(c, 1, 2))
            self.assertNotIn("铜钥匙", app.memory_context(c, 1, 4))
        ask.return_value = "标题\n正文"
        app.generate_chapter(1, 3, "")
        app.review_five(1)
        self.assertEqual(ask.call_count, 6)
        for call in ask.call_args_list:
            prompt = call.args[0]
            self.assertIn("铜钥匙", prompt)
            self.assertIn("本章回收", prompt)
            for excluded in ("其他作品", "未来设定", "旧线索"):
                self.assertNotIn(excluded, prompt)

    def test_memory_changes(self):
        data = dict(book_id=1, kind="人物关系", note="同门", start=2)
        with app.db() as c:
            for invalid in [dict(end=1), dict(note=" "), dict(book_id=99), dict(kind="非法")]:
                with self.assertRaises(ValueError):
                    app.save_memory(c, {**data, **invalid})
            app.save_memory(c, data)
            data.update(id=1, revision=1, archived=True)
            app.save_memory(c, data)
            self.assertEqual(app.memory_context(c, 1, 2), "无")
            with self.assertRaises(ValueError):
                app.save_memory(c, data)
            app.save_memory(c, dict(data, revision=2, archived=False, note="兄妹"))
            self.assertIn("兄妹", app.memory_context(c, 1, 2))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(gc.collect)
        database = patch.object(app, "DB", Path(tmp.name) / "test.db")
        database.start()
        self.addCleanup(database.stop)
        app.init()
        with app.db() as c:
            c.execute("INSERT INTO books(title) VALUES('测试')")

    def chapters(self):
        with app.db() as c:
            return list(c.execute("SELECT * FROM chapters ORDER BY number"))

    def test_upgrade(self):
        with app.db() as c:
            c.execute("INSERT INTO chapters(book_id,number,title,body) VALUES(1,1,'标题','原稿')")
            c.execute("ALTER TABLE chapters DROP COLUMN revision")
            c.execute("ALTER TABLE chapters DROP COLUMN ai_review")
        app.init()
        app.init()
        row = self.chapters()[0]
        self.assertEqual((row["body"], row["revision"], row["ai_review"]), ("原稿", 1, ""))

    @patch("app.ask")
    def test_continue(self, ask):
        ask.side_effect = ["初遇\n雨中相逢", "重逢\n再次相逢", RuntimeError()]
        app.generate_chapter(1, 1, "雨天")
        app.generate_chapter(1, 2, "雨天")
        self.assertIn("雨中相逢", ask.call_args.args[0])
        with self.assertRaises(ValueError):
            app.generate_chapter(1, 1, "")
        with self.assertRaises(RuntimeError):
            app.generate_chapter(1, 3, "")
        self.assertEqual([r["body"] for r in self.chapters()], ["雨中相逢", "再次相逢"])
        self.assertEqual(ask.call_count, 3)

    @patch("app.ask")
    def test_review(self, ask):
        with app.db() as c:
            c.execute("INSERT INTO chapters(book_id,number,title,body,status) VALUES(1,1,'标题','原文','published')")
        ask.side_effect = list(app.ROUNDS)
        app.review_five(1)
        row = self.chapters()[0]
        self.assertEqual(ask.call_count, 5)
        self.assertEqual((row["status"], row["body"]), ("published", "原文"))
        for focus in app.ROUNDS:
            self.assertIn(focus, row["ai_review"])
        ask.side_effect = ["意见", RuntimeError()]
        with self.assertRaises(RuntimeError):
            app.review_five(1)
        self.assertEqual(self.chapters()[0]["ai_review"], row["ai_review"])

        def edit(prompt):
            with app.db() as c:
                c.execute("UPDATE chapters SET body='修改稿',ai_review=''")
            return "旧稿意见"

        ask.side_effect = edit
        with self.assertRaises(ValueError):
            app.review_five(1)
        self.assertEqual(self.chapters()[0]["ai_review"], "")

    @patch.dict(app.os.environ, {"NOVELOS_API_KEY": "dummy-test-only"})
    @patch("app.urllib.request.build_opener")
    def test_error_redaction(self, opener):
        opener.return_value.open.side_effect = ValueError("dummy-test-only")
        with self.assertRaises(RuntimeError) as failure:
            app.ask("测试")
        self.assertNotIn("dummy-test-only", str(failure.exception))
