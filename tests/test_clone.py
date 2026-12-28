"""A fresh clone holds everything: files that .gitignore hides by mistake would be missing there only."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent


@unittest.skipUnless((ROOT / ".git").exists() and shutil.which("git"), "not a git checkout")
class CloneTest(unittest.TestCase):
    def test_init_works_from_a_fresh_clone(self):
        with tempfile.TemporaryDirectory() as folder:
            clone, made = Path(folder, "clone"), Path(folder, "made")
            subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(ROOT), str(clone)], check=True, capture_output=True)
            subprocess.run([sys.executable, "-m", "cockpit", "init", str(made)], cwd=clone, check=True, capture_output=True)
            for place in ("", "areas/finance", "areas/human-resources"):
                self.assertTrue((made / place / ".claude/settings.json").is_file(), place or "the top folder")

    def test_no_template_file_is_ignored(self):
        files = [str(p) for p in (ROOT / "template").rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.name != ".DS_Store"]
        done = subprocess.run(["git", "check-ignore", "--no-index", *files], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(done.stdout, "")


if __name__ == "__main__":
    unittest.main()
