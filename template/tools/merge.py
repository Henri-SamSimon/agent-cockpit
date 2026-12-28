"""The merge gate. It refuses unless everything is proven.

    python3 tools/merge.py <branch>

Run it in the main checkout. It merges when the critic passed this exact commit, the branch holds all of main,
the tests pass in a fresh copy of that commit, and neither branch moved while they ran.
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from review import Refused, config, git, head_of, load_state, on_clean_main


def test(commit, command):
    """Run the tests in a throwaway worktree of exactly this commit."""
    with tempfile.TemporaryDirectory() as folder:
        copy = str(Path(folder) / "copy")
        git("worktree", "add", "--detach", copy, commit)
        try:
            done = subprocess.run(command, cwd=copy, timeout=1800)
        except (OSError, subprocess.SubprocessError) as error:
            raise Refused(f"the tests did not run: {error}") from None
        finally:
            git("worktree", "remove", "--force", copy)
    if done.returncode != 0:
        raise Refused(f"the tests failed on {commit[:10]} (exit {done.returncode})")


def passed(branch, commit):
    entry = load_state().get(branch, {})
    if entry.get("verdict") != "PASS" or entry.get("commit") != commit:
        raise Refused(f"the critic has not passed {branch} at {commit[:10]}: run tools/review.py")


def merge(branch):
    settings = config()
    main = settings["main"]
    on_clean_main(main)
    commit, base = head_of(branch), git("rev-parse", "HEAD")
    passed(branch, commit)
    if git("merge-base", base, commit) != base:
        raise Refused(f"{branch} does not hold all of {main}: rebase it, then have it reviewed again")
    if not settings.get("test"):
        raise Refused('no test command: set "test" in tools/gate.json, like ["python3", "-m", "unittest"]')
    test(commit, settings["test"])

    on_clean_main(main)
    if head_of(branch) != commit or git("rev-parse", "HEAD") != base:
        raise Refused("a branch moved while the tests ran: start again")
    passed(branch, commit)
    git("merge", "--no-ff", "-m", f"Merge {branch}", commit)
    return git("rev-parse", "HEAD")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("branch")
    try:
        done = merge(parser.parse_args(argv).branch)
    except Refused as why:
        print(f"merge: refused: {why}", file=sys.stderr)
        return 1
    print(f"merged {done[:10]}. Now check it live. The way back: git revert -m 1 {done[:10]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
