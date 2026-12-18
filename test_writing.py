import gc
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app


class WritingTest(unittest.TestCase):
    @patch.dict(app.os.environ, {"NOVELOS_API_KEY":"dummy-only", "NOVELOS_MODEL":"writer",
                                 "NOVELOS_MODELS":"editor,writer"})
    @patch("app.urllib.request.build_opener")
    def test_model_and_limit(self, opener):
        settings = dict(book_id=1, first=1, count=1, threshold=80, prompt="", rate="0.125",
                        budget="0.25", writer="writer", reviewer="editor")
        for change in [dict(writer="unknown"), dict(rate="0"), dict(budget="-1")]:
            with self.assertRaises(ValueError), app.db() as c:
                app.create_task(c, {**settings, **change})
        with app.db() as c:
            app.create_task(c, settings)
        client = opener.return_value.open
        response = client.return_value.__enter__.return_value
        response.read.side_effect = [app.json.dumps({"choices":[{"message":{"content":text}}]})
                                     for text in ["标题\n正文","评分：90/100\n建议","评分：85/100\n建议"]]
        self.step()
        self.step()
        with self.assertRaises(app.TaskLimit):
            self.step()
        self.assertEqual(client.call_count, 2)
        self.assertEqual(self.task()["calls"], 2)
        self.assertEqual([app.json.loads(call.args[0].data)["model"] for call in client.call_args_list],
                         ["writer","editor"])
        with app.db() as c:
            app.increase_budget(c, dict(id=1, version=self.task()["version"], budget="0.375", confirmed=True))
        self.step()
        self.assertEqual(self.task()["calls"], 3)
        self.assertEqual(app.model_name(), "writer")

    @patch("app.ask")
    def test_audit_read_only(self, ask):
        self.seed_chapter()
        ask.return_value = '{"report":"待核实","facts":"第2章开门"}'
        data = dict(id=1, revision=1, facts="第1章上锁")
        self.assertEqual(app.audit_chapter(data)["report"], "待核实")
        self.assertIn("第1章上锁", ask.call_args.args[0])
        with self.assertRaises(ValueError):
            app.audit_chapter(dict(data, revision=3))
        self.assertEqual(self.chapters()[0]["body"], "开门")
        self.assertFalse(self.chapters()[0]["ai_review"])

    def test_snapshot_restore(self):
        self.seed_chapter()
        backup = app.backup_database()
        with app.db() as c:
            c.execute("UPDATE chapters SET body='新稿'")
        with self.assertRaises(FileExistsError):
            app.snapshot(backup, app.DB)
        restored = app.restore_copy(backup)
        self.assertEqual(self.chapters()[0]["body"], "新稿")
        self.assertEqual({f.name for f in restored.iterdir()}, {"app.py", "index.html", "novelos.db"})
        with patch.object(app, "DB", restored / "novelos.db"):
            app.startup()
            self.assertEqual(self.chapters()[0]["body"], "开门")
        invalid = backup.parent / "invalid.db"
        invalid.write_bytes(b"invalid data")
        with self.assertRaises(app.sqlite3.DatabaseError):
            app.restore_copy(invalid)
        self.assertEqual(self.chapters()[0]["body"], "新稿")

    @patch("app.ask")
    def test_style_scope(self, ask):
        self.seed_chapter()
        with app.db() as c:
            app.save_memory(c, dict(book_id=1, kind="文风", note="少用形容词", start=2, end=2))
            c.execute("INSERT INTO chapters(book_id,number,title,body) VALUES(1,1,'前','你好。再见。')")
            c.execute("INSERT INTO books(title) VALUES('另一本')")
            c.execute("INSERT INTO chapters(book_id,number,title,body) VALUES(2,1,'其他','其他作品的长句')")
            self.assertIn("平均句长2.0", app.style_reference(c, 1, 2))
            self.assertNotIn("少用形容词", app.memory_context(c, 1, 3))
            self.assertEqual(app.style_reference(c, 1, 1), "")
        ask.return_value = "评分：80/100\n意见"
        app.review_five(1)
        prompts = [call.args[0] for call in ask.call_args_list]
        self.assertIn("因果", prompts[0])
        self.assertIn("称谓", prompts[1])
        self.assertIn("少用形容词", prompts[3])
        self.assertIn("平均句长2.0", prompts[3])
        self.assertNotIn("其他作品的长句", "".join(prompts))

    def test_plan_gaps(self):
        pid = self.blueprint()["id"]
        def save(first, n):
            return self.blueprint(action="save_details", plan_id=pid, start=first, n=n,
                                  previous=[""]*n, notes=["已规划"]*n)["coverage"]
        self.assertEqual(save(3, 1), dict(completed=1, count=4, start=1, n=2))
        self.assertEqual(self.blueprint(plan_id=pid)["id"], pid)
        self.assertEqual(save(1, 2)["start"], 4)
        self.assertEqual(save(4, 1)["n"], 0)

    def blueprint(self, **options):
        data = dict(action="save", book_id=1, plan_id=0, total=10001, size=3000,
                    count=2, summary="主线", volumes=["初遇", "重逢"], confirmed=True)
        return app.planning({**data, **options})

    @patch("app.ask")
    def test_plan_preview_and_validation(self, ask):
        self.assertEqual(app.distribution(10001, 3000, 2), [(1, 2), (3, 4)])
        ask.return_value = '{"summary":"主线","volumes":["第一卷","第二卷"]}'
        self.assertEqual(self.blueprint(action="preview")["summary"], "主线")
        self.assertIsNone(self.blueprint(action="read")["plan"])
        ask.return_value = '{"summary":"主线","volumes":["第一卷"]}'
        for invalid in [dict(action="preview"), dict(confirmed=False), dict(size=0),
                        dict(count=5), dict(volumes=["", "第二卷"])]:
            with self.assertRaises(ValueError):
                self.blueprint(**invalid)
        self.assertIsNone(self.blueprint(action="read")["plan"])

    @patch("app.ask")
    def test_chapter_plan_scope(self, ask):
        pid = self.blueprint()["id"]
        params = dict(book_id=1, plan_id=pid, start=2, n=2, previous=["", ""])
        ask.return_value = '{"notes":["过桥","登岛"]}'
        result = app.planning(dict(params, action="details"))
        self.assertEqual(app.planning(dict(params, action="read_details"))["notes"], ["", ""])
        save = dict(params, action="save_details", confirmed=True, **result)
        app.planning(save)
        for invalid in [save, dict(save, start=4), dict(save, notes=["一条"], previous=result["notes"])]:
            with self.assertRaises(ValueError):
                app.planning(invalid)
        with app.db() as c:
            self.assertIn("2501字", app.plan_context(c, 1, 1))
            self.assertIn("2500字", app.plan_context(c, 1, 2))
            self.assertEqual(app.plan_context(c, 1, 5), "")
            self.assertEqual(app.plan_context(c, 2, 2), "")
        ask.reset_mock()
        ask.return_value = "章名\n正文"
        app.generate_chapter(1, 2, "")
        app.review_five(1)
        app.suggest(dict(id=1, revision=1), revise=True)
        self.assertEqual(ask.call_count, 7)
        for call in ask.call_args_list:
            prompt = call.args[0]
            self.assertIn("过桥", prompt)
            self.assertIn("初遇", prompt)
            self.assertNotIn("登岛", prompt)
            self.assertNotIn("重逢", prompt)
        self.blueprint(plan_id=pid, summary="新主线")
        with self.assertRaises(ValueError):
            self.blueprint(plan_id=pid)
        self.blueprint(plan_id=2, action="restore", source=pid)
        with app.db() as c:
            self.assertIn("过桥", app.plan_context(c, 1, 2))
            self.assertEqual(c.execute("SELECT outline FROM books WHERE id=1").fetchone()[0], "")
        self.assertEqual(self.chapters()[0]["body"], "正文")

    def queue_task(self, book, first=1):
        with app.db() as c:
            tid = app.create_task(c, dict(book_id=book, first=first, count=1, threshold=80, prompt=""))
        return dict(id=tid, version=1, action="start", confirmed=True)

    @patch("app.ask")
    def test_queue_pause_and_resume(self, ask):
        import threading
        started, release = threading.Event(), threading.Event()

        def blocked(prompt):
            started.set()
            release.wait(5)
            return "第一章\n正文"

        ask.side_effect = blocked
        queue = app.TaskQueue()
        task = self.queue_task(1)
        second = self.queue_task(1, 2)
        with self.assertRaises(ValueError):
            queue.schedule(dict(task, confirmed=False))
        queue.schedule(task)
        worker = queue.worker
        try:
            self.assertTrue(started.wait(3))
            for duplicate in (task, second):
                with self.assertRaises(ValueError):
                    queue.schedule(duplicate)
            with self.assertRaises(ValueError):
                queue.manual(dict(task, action="cancel"))
            queue.schedule(dict(task, action="pause"))
            self.assertTrue(queue.snapshot()["pausing"])
        finally:
            release.set()
            worker.join(5)
        self.assertEqual(ask.call_count, 1)
        self.assertEqual(self.task()["stage"], "review")
        restarted = app.TaskQueue()
        self.assertIsNone(restarted.snapshot()["running"])
        with self.assertRaises(ValueError):
            restarted.schedule(task)
        ask.side_effect = ["评分：90/100\n通过"]*5 + ['{"summary":"摘要","items":[],"resolved":[]}']
        restarted.schedule(dict(task, version=2))
        worker = restarted.worker
        if worker:
            worker.join(5)
        self.assertEqual(self.task()["stage"], "confirm")
        self.assertEqual(ask.call_count, 7)
        self.assertIsNone(restarted.snapshot()["running"])

    @patch("app.ask")
    def test_queue_failure_isolation(self, ask):
        import threading
        started, release = threading.Event(), threading.Event()
        with app.db() as c:
            c.execute("INSERT INTO books(title) VALUES('第二本')")
            c.execute("INSERT INTO books(title) VALUES('第三本')")
        tasks = [self.queue_task(book) for book in (1, 2, 3)]
        queue = app.TaskQueue()

        def model(prompt):
            if not started.is_set():
                started.set()
                release.wait(5)
                raise RuntimeError("private-test-string")
            if prompt.startswith("审稿"):
                return "评分：60/100\n意见"
            if prompt.startswith("根据审稿"):
                return "修改建议"
            return "另一章\n正文"

        ask.side_effect = model
        queue.schedule(tasks[0])
        worker = queue.worker
        try:
            self.assertTrue(started.wait(3))
            queue.schedule(tasks[1])
            queue.schedule(tasks[2])
            self.assertEqual(queue.snapshot()["waiting"], [2, 3])
            queue.schedule(dict(tasks[2], action="pause"))
        finally:
            release.set()
            worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertNotIn("private-test-string", str(queue.snapshot()))
        self.assertIn(1, queue.snapshot()["errors"])
        with app.db() as c:
            self.assertEqual([r[0] for r in c.execute("SELECT stage FROM tasks ORDER BY id")],
                             ["generate", "choose", "generate"])
        self.assertEqual(self.chapters()[0]["book_id"], 2)

    @patch.dict(app.os.environ, {"NOVELOS_API_KEY":"dummy-only", "NOVELOS_MODEL":"dummy-only",
                                 "NOVELOS_MODELS":"editor,writer,dummy-only"})
    def test_safe_models(self):
        self.assertEqual(app.allowed_models(), ["editor", "writer"])
        with self.assertRaises(ValueError):
            app.model_name()

    def task(self):
        with app.db() as c:
            return dict(c.execute("SELECT * FROM tasks").fetchone())

    def step(self, action="run", **extra):
        task = self.task()
        app.step_task(dict(id=task["id"], version=task["version"], action=action, **extra))

    @patch("app.ask")
    def test_task_resume(self, ask):
        settings = dict(book_id=1, first=1, count=2, threshold=80, prompt="测试")
        with app.db() as c:
            app.create_task(c, settings)
        with self.assertRaises(ValueError), app.db() as c:
            app.create_task(c, settings)
        report = "评分：70/100\n意见"
        ask.side_effect = ["章名\n初稿", report, RuntimeError(), *([report]*4), "新稿",
                           '{"summary":"开门","items":[],"resolved":[]}', "下章\n继续"]
        self.step()
        self.step()
        with self.assertRaises(RuntimeError):
            self.step()
        app.init()
        self.assertEqual(self.task()["version"], 3)
        with self.assertRaises(ValueError):
            app.step_task(dict(id=1, version=2, action="run"))
        for _ in range(5):
            self.step()
        self.assertIn("第2轮", ask.call_args_list[3].args[0])
        self.assertEqual(self.task()["stage"], "choose")
        self.assertEqual(self.chapters()[0]["body"], "初稿")
        with self.assertRaises(ValueError):
            self.step("apply")
        self.step("apply", confirmed=True)
        self.assertEqual(self.chapters()[0]["body"], "新稿")
        with app.db() as c:
            self.assertEqual(c.execute("SELECT body FROM chapter_history").fetchone()[0], "初稿")
        self.step()
        self.step("apply", confirmed=True, **app.json.loads(self.task()["payload"]))
        self.step()
        self.assertIn("开门", ask.call_args.args[0])
        self.assertEqual(len(self.chapters()), 2)
        self.step("cancel")
        self.assertEqual(self.task()["stage"], "cancel")

    @patch("app.urllib.request.build_opener")
    @patch.dict(app.os.environ, {"NOVELOS_API_KEY": "dummy-only"})
    def test_task_calls(self, opener):
        with app.db() as c:
            app.create_task(c, dict(book_id=1, first=1, count=1, threshold=80, prompt=""))
        response = opener.return_value.open.return_value.__enter__.return_value
        response.read.side_effect = [app.json.dumps({"choices":[{"message":{"content":text}}]})
                                     for text in ["标题\n内容", *(["评分：80/100\n通过"]*5),
                                                  '{"summary":"摘要","items":[],"resolved":[]}']]
        for _ in range(7):
            self.step()
        self.assertEqual(self.task()["calls"], 7)
        self.assertEqual(self.task()["stage"], "confirm")
        self.step("skip", confirmed=True)
        self.assertEqual(self.task()["stage"], "done")

    def seed_chapter(self):
        with app.db() as c:
            c.execute("INSERT INTO chapters(book_id,number,title,body) VALUES(1,2,'门','开门')")
            app.save_memory(c, dict(book_id=1, kind="伏笔", start=1, note="钥匙"))

    @patch("app.ask")
    def test_extract_confirm(self, ask):
        self.seed_chapter()
        source = dict(id=1, revision=1)
        ask.return_value = '{"summary":"开门","items":[{"kind":"人物关系","note":"同门"}],"resolved":[1]}'
        suggestions = app.suggest(source)
        data = dict(**source, **suggestions, confirmed=True)
        with app.db() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM memories").fetchone()[0], 1)
            app.accept_suggestions(c, data)
        with app.db() as c:
            self.assertEqual(c.execute("SELECT end FROM memories WHERE id=1").fetchone()[0], 2)
            self.assertIn("同门", app.memory_context(c, 1, 3))
            self.assertNotIn("钥匙", app.memory_context(c, 1, 3))
        for bad in ("非 JSON", '{"summary":"摘要","items":[],"resolved":[99]}'):
            ask.return_value = bad
            with self.assertRaises(ValueError):
                app.suggest(source)

    def test_accept_atomic(self):
        self.seed_chapter()
        data = dict(id=1, revision=1, confirmed=True, items=[dict(kind="时间线", note="开门")],
                    resolved=[dict(id=1, revision=99)])
        for change in [{}, {"confirmed": False}, {"revision": 2}]:
            with self.assertRaises(ValueError), app.db() as c:
                app.accept_suggestions(c, {**data, **change})
        with app.db() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM memories").fetchone()[0], 1)

    @patch("app.ask")
    def test_scoring_and_revision_preview(self, ask):
        self.seed_chapter()
        source = dict(id=1, revision=1)
        with self.assertRaises(ValueError):
            app.suggest(source, revise=True)
        ask.side_effect = [f"评分：{n}/100\n建议" for n in range(80, 85)] + ["修订后正文"]
        app.review_five(1)
        self.assertEqual(app.suggest(source, revise=True)["body"], "修订后正文")
        self.assertIn("五轮均分：82.0/100 · 评级 B", ask.call_args.args[0])
        self.assertEqual(self.chapters()[0]["body"], "开门")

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
