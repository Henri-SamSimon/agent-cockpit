import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cockpit import template_init


def init(folder):
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        return template_init.main([str(folder)]), out.getvalue()


def snapshot(folder):
    return {str(p.relative_to(folder)): (p.read_bytes(), p.stat().st_mtime_ns) for p in Path(folder).rglob("*") if p.is_file()}


class Init(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "system"

    def test_an_empty_folder_gets_everything_and_a_second_run_changes_nothing(self):
        code, said = init(self.folder)
        self.assertEqual(code, 0)
        made = snapshot(self.folder)
        for name in ("CLAUDE.md", "README.md", "areas/finance/CLAUDE.md", "areas/human-resources/CLAUDE.md", "briefs/worker-brief.md",
                     "rules/karpathy.md", "rules/workflow.md", "rules/report-format.md", ".claude/settings.json",
                     "areas/finance/.claude/settings.json", "hooks/guard.py", "tools/review.py", "tools/merge.py", "tools/gate.json"):
            self.assertIn(name, made)
            self.assertIn(f"made  {name}", said)
        code, said = init(self.folder)
        self.assertEqual((code, snapshot(self.folder)), (0, made))
        self.assertNotIn("made ", said)

    def test_a_file_that_is_there_is_not_overwritten(self):
        self.folder.mkdir()
        (self.folder / "CLAUDE.md").write_text("mine")
        init(self.folder)
        self.assertEqual((self.folder / "CLAUDE.md").read_text(), "mine")

    def test_it_says_when_the_guard_is_not_switched_on(self):
        (self.folder / ".claude").mkdir(parents=True)
        (self.folder / ".claude" / "settings.json").write_text("{}")
        for _ in range(2):
            code, said = init(self.folder)
            self.assertIn("NOT switched on", said.split("Read ")[-1])
            self.assertIn('"PreToolUse"', said)

    def test_no_warning_when_the_guard_is_there(self):
        init(self.folder)
        self.assertNotIn("NOT switched on", init(self.folder)[1])

    def test_after_a_failed_init_there_is_nothing_to_read_next(self):
        self.folder.mkdir()
        (self.folder / "rules").write_text("a file where a folder belongs")
        (self.folder / "areas").mkdir()
        (self.folder / "areas").chmod(0o500)
        self.addCleanup((self.folder / "areas").chmod, 0o700)
        code, said = init(self.folder)
        self.assertEqual(code, 1)
        self.assertNotIn("next", said)

    def test_every_settings_file_points_at_the_guard(self):
        init(self.folder)
        for file in self.folder.rglob("settings.json"):
            command = json.loads(file.read_text())["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
            path = command.split('"')[1].replace("$CLAUDE_PROJECT_DIR", str(file.parents[1]))
            self.assertTrue(Path(path).resolve().is_file(), path)


if __name__ == "__main__":
    unittest.main()
