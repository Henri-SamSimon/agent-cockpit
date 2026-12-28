"""The guard sees commands as text here. None of them is run."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[2] / "template" / "hooks" / "guard.py"
sys.path.insert(0, str(HOOK.parent))
sys.dont_write_bytecode = True      # no cache files inside the template
from guard import check  # noqa: E402

REFUSED = [
    "git push origin main", "git push -u origin master", "git push origin feature:main", "git push origin HEAD",
    "git push origin job/a:refs/heads/main", "git push origin --delete main", "git push", "git push origin", "git push --all origin",
    "git push -f origin job/a", "git push --force origin job/a", "git push --force-with-lease origin job/a", "git push origin +job/a",
    "git push --mirror origin job/a", "git -C ../x push origin main", "cd x && git push origin main", "git status; git push origin main",
    "echo ok\ngit push origin main", "git merge job/a", "git -c a=b merge --no-ff job/a", "gh pr merge 3 --squash",
    "gh api repos/o/r/pulls/1/merge -X PUT", "rm -rf build", "rm -fr build", "rm -r -f build", "rm --recursive --force build", "/bin/rm -Rf x",
    "find . -name x -exec rm -rf {} +", "sudo ls", "FOO=1 sudo ls", "env sudo ls", "echo $(sudo cat x)", "true | sudo tee x",
    "bash -c 'rm -rf x'", "sh -lc \"git push origin main\"", "eval 'sudo ls'", "echo `sudo id`", "git push origin main 'open",
    "git push origin 2>&1", "git push origin main >log 2>&1", "rm >/dev/null -rf x", "echo a # a note\nsudo ls", "ls > x; sudo ls",
    "if sudo ls; then echo ok; fi", "while sudo ls; do :; done", "until sudo ls; do :; done", "if true; then :; elif sudo ls; then :; fi",
    "timeout 60 sudo ls", "timeout -s KILL 60 git push origin main", "nice -n 10 sudo ls", "xargs -n 1 sudo ls", "env -u V sudo ls",
    "caffeinate sudo ls", "caffeinate -t 60 sudo ls", "time -p sudo ls",
    'echo "$(sudo ls)"', 'x="$(git push origin main)"', 'echo "`sudo ls`"', 'echo "a $(echo "$(sudo ls)")"',
    "git push origin heads/main", "git push origin job/a:heads/master",
    "gh -R o/r pr merge 3", "gh pr -R o/r merge 3", "gh pr --repo o/r merge 3", "gh --repo=o/r pr merge 3",
    "bash <<EOF\nsudo ls\nEOF", "cat <<EOF | sh\nrm -rf x\nEOF", "cat <<EOF\n$(sudo ls)\nEOF", "cat <<EOF\nhi\nEOF\nsudo ls",
    "echo '<<EOF'\nsudo ls\nEOF", 'echo "<<EOF"\nsudo ls\nEOF', "echo a # <<EOF\nsudo ls\nEOF", "echo $((1<<n))\nsudo ls",
]
ALLOWED = [
    "git push origin job/a", "git push -u origin job/fix-main-menu", "git merge --abort", "git rebase main", "git fetch origin main",
    "git log main", "rm build/a.txt", "rm -r build", "rm -f a.txt", "python3 tools/merge.py job/a", "gh pr create --fill",
    "gh pr view 3", "git push origin job/a 2>&1 | tail -5", "ls # nothing to see", "echo 'sudo is not used here'", "grep -rn 'rm -rf' rules", "git commit -m 'do not git push origin main'",
    "cat > notes.md <<'EOF'\nsudo ls\ngit push origin main\nEOF", "cat <<-EOF > x\n\trm -rf build, don't\n\tEOF\nls",
    "git commit -m \"$(cat <<'EOF'\nNo sudo here; it's refused: rm -rf x\nEOF\n)\"", "cat <<'EOF'\n$(sudo ls)\nEOF",
    "echo '$(sudo ls)'", "echo '`sudo ls`'", "if git diff --quiet; then echo same; fi", "timeout 60 git push origin job/a",
    "nice -n 10 make", "xargs -n 1 echo sudo", "env -u V python3 x.py", "gh -R o/r pr view 3", 'echo "$(date)"', "grep x <<< 'sudo ls'",
]


class Guard(unittest.TestCase):
    def test_refused(self):
        for command in REFUSED:
            with self.subTest(command):
                self.assertIsNotNone(check(command))

    def test_allowed(self):
        for command in ALLOWED:
            with self.subTest(command):
                self.assertIsNone(check(command))

    def test_as_a_hook(self):
        def hook(text):
            return subprocess.run([sys.executable, str(HOOK)], input=text, capture_output=True, text=True)
        bad = hook(json.dumps({"tool_name": "Bash", "tool_input": {"command": "sudo ls"}}))
        self.assertEqual(bad.returncode, 2)
        self.assertIn("Refused", bad.stderr)
        self.assertEqual(hook(json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}})).returncode, 0)
        for broken in ("not json", json.dumps({"tool_name": "Bash"})):
            self.assertEqual(hook(broken).returncode, 2)


if __name__ == "__main__":
    unittest.main()
