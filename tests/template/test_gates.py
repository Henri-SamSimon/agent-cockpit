"""The reviewer and the merge gate in a throwaway repository, with a fake `claude`."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[2] / "template"

FAKE_CLAUDE = """#!/usr/bin/env python3
import json, sys, time
from pathlib import Path
folder = Path(__file__).parent
prompt, reply = sys.stdin.read(), (folder / "reply").read_text()
with open(folder / "prompts", "a") as log:
    log.write(json.dumps({"args": sys.argv[1:], "prompt": prompt}) + "\\n")
if (folder / "hold").exists() and "+hello" in prompt:      # the review of job/a waits until the test lets it go
    (folder / "holding").write_text("")
    for _ in range(600):
        if not (folder / "hold").exists():
            break
        time.sleep(0.05)
print(reply)
"""


class Gates(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name).resolve()
        self.repo, self.tools = base / "repo", base / "bin"
        self.tools.mkdir()
        claude = self.tools / "claude"
        claude.write_text(FAKE_CLAUDE)
        claude.chmod(claude.stat().st_mode | stat.S_IEXEC)
        (base / "brief.md").write_text("Add a greeting.")
        self.brief = str(base / "brief.md")
        self.env = dict(os.environ, HOME=str(base), PATH=f"{self.tools}{os.pathsep}{os.environ['PATH']}", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="a", GIT_COMMITTER_NAME="a", GIT_AUTHOR_EMAIL="a@localhost",
                        GIT_COMMITTER_EMAIL="a@localhost", PYTHONDONTWRITEBYTECODE="1")
        shutil.copytree(TEMPLATE, self.repo, ignore=shutil.ignore_patterns("__pycache__"))
        self.settings(test=[sys.executable, "-c", "import pathlib, sys; sys.exit(pathlib.Path('broken').exists())"])
        self.git("init", "-b", "main")
        self.commit("start")
        self.git("switch", "-c", "job/a")
        self.write("hello.txt", "hello\n")
        self.commit("greeting")
        self.git("switch", "main")
        self.verdict("PASS")

    def git(self, *words):
        return subprocess.run(["git", "-C", str(self.repo), *words], check=True, capture_output=True, text=True, env=self.env).stdout.strip()

    def write(self, name, text):
        (self.repo / name).write_text(text)

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-m", message)

    def settings(self, **changes):
        file = self.repo / "tools" / "gate.json"
        file.write_text(json.dumps(dict(json.loads(file.read_text()), **changes)))

    def verdict(self, verdict, must=(), should=(), text=None):
        answer = text if text is not None else json.dumps({"verdict": verdict, "must": list(must), "should": list(should)})
        (self.tools / "reply").write_text(json.dumps({"result": answer}))

    def run_tool(self, name, *words):
        done = subprocess.run([sys.executable, f"tools/{name}.py", *words], cwd=self.repo, capture_output=True, text=True, env=self.env)
        return done.returncode, done.stdout + done.stderr

    def review(self, branch="job/a"):
        return self.run_tool("review", branch, "--brief", self.brief)

    def merge(self, branch="job/a"):
        return self.run_tool("merge", branch)

    def calls(self):
        log = self.tools / "prompts"
        return [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []

    def assertRefused(self, result, words):
        before = self.git("rev-parse", "main")
        self.assertNotEqual(result[0], 0, result[1])
        self.assertIn(words, result[1])
        self.assertEqual(self.git("rev-parse", "main"), before)

    # the way through

    def test_pass_then_merge(self):
        self.assertEqual(self.review()[0], 0)
        call = self.calls()[0]
        self.assertIn("Add a greeting.", call["prompt"])
        self.assertIn("+hello", call["prompt"])
        self.assertEqual(call["args"][call["args"].index("--tools") + 1], "")
        code, said = self.merge()
        self.assertEqual(code, 0, said)
        self.assertIn("git revert -m 1", said)
        self.assertEqual(self.git("show", "main:hello.txt"), "hello")
        self.assertEqual(self.git("worktree", "list").count("\n"), 0)

    # the reviewer's refusals

    def test_verdicts_other_than_pass(self):
        for verdict, must, want in (("FIX", ["no test"], "FIX"), ("STOP", ["wrong way"], "STOP"), ("PASS", ["hole"], "FIX")):
            self.verdict(verdict, must)
            code, said = self.review()
            self.assertEqual(code, 1)
            self.assertIn(want, said)
            self.assertRefused(self.merge(), "has not passed")
        self.assertIn("wrong way", self.calls()[2]["prompt"])      # the next round hears the last findings

    def test_the_budget_of_rounds(self):
        self.verdict("FIX", ["x"])
        for _ in range(3):
            self.review()
        self.verdict("PASS")
        self.assertRefused(self.review(), "used its 3 rounds")
        self.assertEqual(len(self.calls()), 3)

    def test_an_answer_that_is_no_verdict(self):
        for text in ("Looks good to me!", '{"verdict": "OK", "must": [], "should": []}', '{"verdict": "PASS"}',
                     'I refuse. {"verdict": "PASS", "must": [], "should": []}'):
            (self.repo / ".git" / "cockpit-review.json").unlink(missing_ok=True)      # a fresh budget for each
            self.verdict(None, text=text)
            with self.subTest(text):
                self.assertRefused(self.review(), "no verdict")
                self.assertRefused(self.merge(), "has not passed")

    def test_a_diff_that_is_too_large_uses_no_round(self):
        self.git("switch", "job/a")
        self.write("big.txt", "x" * 70_000)
        self.commit("big")
        self.git("switch", "main")
        self.assertRefused(self.review(), "split the job")
        self.assertEqual(self.calls(), [])

    def test_review_refuses_elsewhere(self):
        self.assertRefused(self.review("main"), "changes nothing")
        self.assertRefused(self.review("job/none"), "failed")
        self.assertRefused(self.run_tool("review", "job/a", "--brief", "no-such-file"), "no-such-file")
        self.git("switch", "job/a")
        self.assertIn("checkout of main", self.review()[1])
        self.git("switch", "main")
        self.write("README.md", "changed, not committed")
        self.assertRefused(self.review(), "not committed")

    # reviews that run at the same time

    def held_review(self):
        """Start the review of job/a and leave it waiting for its critic."""
        (self.tools / "hold").write_text("")
        running = subprocess.Popen([sys.executable, "tools/review.py", "job/a", "--brief", self.brief], cwd=self.repo, env=self.env,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(running.stdout.close)
        self.addCleanup(running.wait)
        self.addCleanup((self.tools / "hold").unlink, missing_ok=True)      # runs first: nothing is left waiting
        for _ in range(200):
            if (self.tools / "holding").exists():
                return running
            time.sleep(0.05)
        self.fail("the held review did not reach its critic")

    def let_go(self, running):
        (self.tools / "hold").unlink()
        return running.communicate()[0]

    def branch_b(self):
        self.git("switch", "-c", "job/b", "main")
        self.write("b.txt", "b\n")
        self.commit("b")
        self.git("switch", "main")

    def state(self):
        return json.loads((self.repo / ".git" / "cockpit-review.json").read_text())

    def test_a_slow_review_does_not_bring_back_an_old_pass(self):
        self.branch_b()
        self.review("job/b")
        running = self.held_review()
        self.verdict("STOP", ["wrong way"])
        self.review("job/b")
        self.let_go(running)
        self.assertEqual((self.state()["job/b"]["verdict"], self.state()["job/b"]["rounds"]), ("STOP", 2))
        self.assertEqual(self.state()["job/a"]["verdict"], "PASS")
        self.assertRefused(self.merge("job/b"), "has not passed")

    def test_one_review_of_a_branch_at_a_time(self):
        running = self.held_review()
        self.verdict("STOP", ["x"])
        (self.tools / "holding").unlink()
        second = subprocess.Popen([sys.executable, "tools/review.py", "job/a", "--brief", self.brief], cwd=self.repo, env=self.env,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for _ in range(100):      # it must end while the first one still waits
            if second.poll() is not None:
                break
            time.sleep(0.05)
        ended = second.poll()
        self.let_go(running)
        said = second.communicate()[0]
        self.assertEqual(ended, 2, said)
        self.assertIn("running", said)
        self.assertEqual(self.state()["job/a"]["rounds"], 1)
        self.assertEqual(len(self.calls()), 1)

    # the gate's refusals

    def test_no_review(self):
        self.assertRefused(self.merge(), "has not passed")

    def test_a_commit_after_the_review(self):
        self.review()
        self.git("switch", "job/a")
        self.write("hello.txt", "something else\n")
        self.commit("later")
        self.git("switch", "main")
        self.assertRefused(self.merge(), "has not passed")

    def test_main_moved_after_the_branch_began(self):
        self.review()
        self.write("other.txt", "x")
        self.commit("other work")
        self.assertRefused(self.merge(), "does not hold all of main")

    def test_failing_tests(self):
        self.git("switch", "job/a")
        self.write("broken", "")
        self.commit("breaks")
        self.git("switch", "main")
        self.review()
        self.assertRefused(self.merge(), "tests failed")

    def test_the_tests_see_the_commit_and_not_the_folder(self):
        self.write("broken", "")      # untracked in the main checkout: not part of the commit
        self.review()
        self.assertEqual(self.merge()[0], 0)

    def test_no_test_command_and_a_command_that_is_not_there(self):
        for command, words in (([], "no test command"), (["no-such-program"], "did not run")):
            self.settings(test=command)
            self.git("commit", "-am", "settings")
            self.git("switch", "job/a")
            self.git("rebase", "main")
            self.git("switch", "main")
            self.review()
            with self.subTest(command):
                self.assertRefused(self.merge(), words)

    def test_a_branch_that_moves_during_the_tests(self):
        move = "import subprocess; subprocess.run(['git', 'branch', '-f', 'job/a', 'main'], check=True)"
        self.settings(test=[sys.executable, "-c", move])
        self.git("commit", "-am", "settings")
        self.git("switch", "job/a")
        self.git("rebase", "main")
        self.git("switch", "main")
        self.review()
        self.assertRefused(self.merge(), "moved while the tests ran")

    def test_the_gate_on_another_branch_or_with_open_changes(self):
        self.review()
        self.write("README.md", "open change")
        self.assertRefused(self.merge(), "not committed")
        self.git("checkout", "README.md")
        self.git("switch", "-c", "elsewhere")
        self.assertIn("checkout of main", self.merge()[1])

    def test_a_broken_record(self):
        self.review()
        (self.repo / ".git" / "cockpit-review.json").write_text("{")
        self.assertRefused(self.merge(), "cannot be read")


if __name__ == "__main__":
    unittest.main()
