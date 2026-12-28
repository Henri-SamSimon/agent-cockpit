import io
import json
import os
import sqlite3
import stat
import tempfile
import threading
import time
import tomllib
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path
from unittest import mock

from cockpit.measure import api, ask, cli, collect
from tests.measure import fixture

TODAY = date(2026, 12, 21)
HERE = Path(ask.__file__).parent
QUESTIONS = tomllib.loads((HERE / "questions.toml").read_text(encoding="utf-8"))["question"]


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.settings = fixture.make(self.home)
        self.db = collect.db_path(self.settings)
        self.run_collect()

    def run_collect(self):
        return collect.collect(self.settings, today=TODAY)

    def query(self, sql):
        conn = sqlite3.connect(self.db)
        try:
            return conn.execute(sql, {"today": TODAY.isoformat()} if ":today" in sql else {}).fetchall()
        finally:
            conn.close()


class Collect(Base):
    def test_every_known_question(self):
        for q in QUESTIONS:
            if "tokens per merged" in q["question"]:
                self.give_prs()
            with self.subTest(q["question"]):
                self.assertEqual([list(r) for r in self.query(q["sql"])], q["rows"])

    def give_prs(self):
        conn = sqlite3.connect(self.db)
        with conn:
            conn.execute("UPDATE repo_day SET merged_prs = 1 WHERE day >= '2026-12-15'")
        conn.close()

    def test_a_second_run_changes_no_number(self):
        def all_rows():
            return [self.query(f"SELECT * FROM {t} ORDER BY 1, 2, 3") for t in ("session_day", "session_day_model", "session_day_tool")]
        before = all_rows()
        self.run_collect()
        self.assertEqual(all_rows(), before)

    def test_no_text_reaches_the_database(self):
        self.assertNotIn(fixture.SECRET.encode(), self.db.read_bytes())

    def test_a_skipped_folder_is_not_counted(self):
        self.settings.skip = [self.home / "work" / "people"]
        self.db.rename(self.db.with_suffix(".old"))
        self.run_collect()
        self.assertEqual(self.query("SELECT DISTINCT area FROM session_day"), [("Finance",)])

    def test_skip_follows_links(self):
        link = self.home / "link"
        link.symlink_to(self.home / "work")
        self.settings.skip = [link / "people"]      # the sessions name the real folder
        self.run_collect()
        self.assertEqual(self.query("SELECT DISTINCT area FROM session_day"), [("Finance",)])

    def test_a_vanished_folder_keeps_the_area_an_earlier_run_saw(self):
        self.settings.areas = []
        (self.home / "work" / "people").rmdir()
        self.run_collect()
        self.assertEqual(self.query("SELECT DISTINCT area FROM session_day WHERE session_id = 'three'"), [("Human Resources",)])

    def test_pull_requests_come_from_gh_and_unknown_is_not_zero(self):
        fixture.git(self.home / "work" / "books", "remote", "add", "origin", "https://github.com/invented/books.git")
        tools = self.home / "bin"
        tools.mkdir()
        gh = tools / "gh"
        gh.write_text('#!/bin/sh\necho \'[{"mergedAt": "2026-12-20T12:00:00Z"}]\'\n')
        gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
        with mock.patch.dict(os.environ, PATH=f"{tools}{os.pathsep}{os.environ['PATH']}"):
            self.run_collect()
        self.assertEqual(self.query("SELECT SUM(merged_prs) FROM repo_day"), [(1,)])
        self.assertEqual(self.query("SELECT pr_status FROM repo"), [("ok",)])
        gh.write_text("#!/bin/sh\nexit 1\n")
        with mock.patch.dict(os.environ, PATH=f"{tools}{os.pathsep}{os.environ['PATH']}"):
            self.run_collect()
        self.assertEqual(self.query("SELECT pr_status FROM repo"), [("unavailable",)])
        names = [t["name"] for t in api.summary(self.settings, today=TODAY)["totals"]]
        self.assertFalse([n for n in names if "pull request" in n])

    def test_a_stash_is_not_a_commit(self):
        books = self.home / "work" / "books"
        (books / "a").write_text("1")
        fixture.git(books, "add", "a")
        fixture.git(books, "commit", "-m", "a", day="2026-12-20")
        (books / "a").write_text("2")
        fixture.git(books, "stash", day="2026-12-20")
        self.run_collect()
        self.assertEqual(self.query("SELECT SUM(commits) FROM repo_day"), [(3,)])

    def test_a_second_project_with_the_same_name_counts_nothing_twice(self):
        other = self.home / "other" / "books"
        other.mkdir(parents=True)
        fixture.git(other, "init", "-b", "main")
        fixture.git(other, "commit", "--allow-empty", "-m", "step", day="2026-12-19")
        fixture.write(self.home / ".claude/projects/-other-books/z.jsonl", [fixture.line("2026-12-21", 0, "z1", cwd=str(other))])
        self.run_collect()
        self.assertEqual(self.query("SELECT name, SUM(commits) FROM repo JOIN repo_day ON repo_day.repo_id = repo.id"
                                    " GROUP BY repo.id ORDER BY 1"), [("other/books", 1), ("work/books", 2)])
        self.assertNotIn(str(self.home), json.dumps(api.summary(self.settings, today=TODAY)))

    def test_rows_go_when_their_folder_is_skipped_later(self):
        transcripts = self.home / ".claude" / "projects" / "-work-people"
        (transcripts / "three.jsonl").rename(self.home / "gone")      # even a session whose transcript is gone
        self.settings.skip = [self.home / "work"]
        self.run_collect()
        for table in ("session_day", "session_day_model", "session_day_tool", "repo", "repo_day", "place"):
            self.assertEqual(self.query(f"SELECT COUNT(*) FROM {table}"), [(0,)], table)

    def test_every_metric_has_a_definition(self):
        text = (HERE / "metrics.toml").read_text(encoding="utf-8")
        metrics = tomllib.loads(text)
        self.assertTrue(all(m["definition"] and m["unit"] and m["table"] for m in metrics.values()))


class Summary(Base):
    def numbers(self, data):
        return {t["name"]: t["value"] for t in data["totals"]}

    def chart(self, data, title):
        return next(c["rows"] for c in data["charts"] if c["title"] == title)

    def test_totals_weeks_areas_and_models(self):
        data = api.summary(self.settings, today=TODAY)
        totals = self.numbers(data)
        self.assertEqual((totals["Active time, last 7 days"], totals["Active time, 7 days before"]), (23, 5))
        self.assertEqual((totals["Tokens, last 7 days"], totals["Tokens, 7 days before"]), (5160, 30))
        self.assertEqual((totals["Sessions, 14 days"], totals["Commits, 14 days"]), (3, 2))
        self.assertEqual([r["name"] for r in self.chart(data, "Tokens per area")], ["Finance", "Human Resources"])
        self.assertEqual(self.chart(data, "Tokens per model")[0], {"name": "model-large", "value": 4630})
        self.assertEqual(len(self.chart(data, "Active minutes per day")), 14)
        self.assertFalse([name for name in totals if "pull request" in name])      # no GitHub remote: unknown
        self.assertIn("not known", data["note"])

    def test_tokens_per_merged_pull_request(self):
        conn = sqlite3.connect(self.db)
        with conn:
            conn.execute("UPDATE repo SET pr_status = 'ok'")
            conn.execute("UPDATE repo_day SET merged_prs = 1")
        conn.close()
        data = api.summary(self.settings, today=TODAY)
        self.assertEqual(self.numbers(data)["Merged pull requests, last 7 days"], 2)
        self.assertEqual(self.numbers(data)["Tokens per merged pull request, 14 days"], 2595)
        self.assertEqual(self.chart(data, "Tokens per merged pull request, by area"), [{"name": "Finance", "value": 2315}])

    def test_without_a_database_the_numbers_are_empty(self):
        self.db.rename(self.db.with_suffix(".old"))
        data = api.summary(self.settings, today=TODAY)
        self.assertIn("collect", data["note"])
        self.assertEqual((data["totals"], data["charts"]), ([], []))
        self.assertFalse(self.db.exists())

    def test_demo_has_the_same_shape_and_the_invented_company(self):
        demo = api.demo(TODAY)
        self.assertEqual(sorted(r["name"] for r in self.chart(demo, "Tokens per area")), ["Engineering", "Finance", "Human Resources", "Marketing"])
        self.assertGreater(self.numbers(demo)["Tokens per merged pull request, 14 days"], 0)
        self.assertTrue(all(type(r["value"]) is int for c in demo["charts"] for r in c["rows"]))
        json.dumps(demo)


FAKE_CLAUDE = """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
folder = Path(__file__).parent
prompt = sys.stdin.read()
with open(folder / "calls", "a") as log:
    log.write(json.dumps({"args": sys.argv[1:], "prompt": prompt}) + "\\n")
replies = json.loads((folder / "replies").read_text())
print(json.dumps(replies.pop(0)))
(folder / "replies").write_text(json.dumps(replies))
"""


class Ask(Base):
    def setUp(self):
        super().setUp()
        self.settings.raw["ask"] = {"enabled": True, "usd_per_day": 1.0}
        self.tools = self.home / "bin"
        self.tools.mkdir()
        claude = self.tools / "claude"
        claude.write_text(FAKE_CLAUDE)
        claude.chmod(claude.stat().st_mode | stat.S_IEXEC)
        patch = mock.patch.dict(os.environ, PATH=f"{self.tools}{os.pathsep}{os.environ['PATH']}")
        patch.start()
        self.addCleanup(patch.stop)

    def replies(self, *answers, cost=0.01):
        (self.tools / "replies").write_text(json.dumps([{"result": json.dumps(a), "total_cost_usd": cost} for a in answers]))

    def calls(self):
        log = self.tools / "calls"
        return [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []

    def ask(self):
        return ask.ask("How many minutes this week?", self.settings, today=TODAY.isoformat())

    def test_a_question_gets_an_answer_and_the_sql(self):
        sql = QUESTIONS[0]["sql"]
        self.replies({"sql": sql}, {"answer": "The sessions were active 23 minutes."})
        result = self.ask()
        self.assertEqual((result["sql"], result["rows"], result["unverified"]), (sql, [[23.0]], []))
        args = self.calls()[0]["args"]
        self.assertEqual(args[args.index("--tools") + 1], "")
        self.assertNotIn(fixture.SECRET, self.calls()[0]["prompt"])

    def test_a_number_that_is_not_in_the_rows_is_named(self):
        self.replies({"sql": QUESTIONS[0]["sql"]}, {"answer": "23 minutes, which is 41% more, about 9.9k."})
        self.assertEqual(self.ask()["unverified"], ["41%", "9.9k"])

    def test_off_until_switched_on(self):
        for value in ({}, {"enabled": False}, {"enabled": "yes"}):
            self.settings.raw["ask"] = value
            with self.assertRaisesRegex(ask.AskError, "off"):
                self.ask()
        self.assertEqual(self.calls(), [])

    def test_the_dollar_limit_of_a_day(self):
        self.settings.raw["ask"]["usd_per_day"] = 0.015
        self.replies({"sql": QUESTIONS[0]["sql"]}, {"answer": "no"}, cost=0.015)
        with self.assertRaisesRegex(ask.AskError, "used up"):
            self.ask()
        self.assertEqual(len(self.calls()), 1)
        args = self.calls()[0]["args"]
        self.assertEqual(args[args.index("--max-budget-usd") + 1], "0.01")

    def test_a_call_without_a_known_cost_counts_in_full(self):
        (self.tools / "replies").write_text(json.dumps([{"is_error": True}]))
        with self.assertRaisesRegex(ask.AskError, "no usable answer"):
            self.ask()
        self.assertEqual(self.query("SELECT usd FROM ask_cost"), [(0.5,)])

    def test_the_limit_holds_for_two_questions_at_once(self):
        other = sqlite3.connect(self.db, isolation_level=None)
        other.execute("BEGIN IMMEDIATE")                                      # another question is booking
        other.execute("INSERT INTO ask_cost VALUES (?, 1.0)", (TODAY.isoformat(),))
        self.replies({"sql": QUESTIONS[0]["sql"]})
        said = []

        def second():
            try:
                self.ask()
            except ask.AskError as error:
                said.append(str(error))
        thread = threading.Thread(target=second)
        thread.start()
        time.sleep(0.5)
        other.execute("COMMIT")
        other.close()
        thread.join()
        self.assertIn("used up", said[0])
        self.assertEqual(self.calls(), [])

    def test_only_reading_is_run(self):
        before = self.db.read_bytes()
        for sql in ("DELETE FROM session_day", "SELECT 1; DELETE FROM session_day", "ATTACH 'x' AS y", "PRAGMA table_info(repo)",
                    "WITH a AS (SELECT 1) DELETE FROM session_day", "SELECT load_extension('x')", "SELECT folder FROM place", "SELECT COUNT(*) FROM place",
                    "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT i FROM n",
                    "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT count(*) FROM n", None):
            with self.subTest(sql), mock.patch.object(ask, "SECONDS", 0.2), self.assertRaises(ask.AskError):
                ask.guarded(self.db, sql, TODAY.isoformat())
        self.assertEqual(self.db.read_bytes(), before)

    def test_cli(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), mock.patch.object(Path, "home", return_value=self.home):
            code = cli.main(["collect", "--config", str(self.home / "cockpit.toml"), "--db", str(self.db)])
            asked = cli.main(["ask", "why?", "--config", str(self.home / "cockpit.toml")])
        self.assertEqual((code, asked), (0, 2))
        self.assertIn("sessions: 3", out.getvalue())
        self.assertIn("ask is off", err.getvalue())


if __name__ == "__main__":
    unittest.main()
