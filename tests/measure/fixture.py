"""An invented computer: two areas, three sessions, one git project. Every number is made up."""
import json
import os
import subprocess
from datetime import datetime
from pathlib import Path

from cockpit import config

SECRET = "THE-TEXT-OF-A-MESSAGE"


def line(day, minute, uuid, kind="assistant", cwd="", mid=None, model="model-large", usage=(0, 0, 0, 0), tools=()):
    """One transcript line. The time is local, so the days come out the same in every time zone."""
    at = datetime.fromisoformat(f"{day}T12:{minute:02d}:00").astimezone().isoformat()
    row = {"type": kind, "uuid": uuid, "timestamp": at, "cwd": cwd, "message": {"content": SECRET}}
    if kind == "assistant":
        keys = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
        content = [{"type": "text", "text": SECRET}]
        content += [{"type": "tool_use", "id": i, "name": name, "input": {"path": SECRET}} for i, name in tools]
        row["message"] = {"id": mid or uuid, "model": model, "usage": dict(zip(keys, usage)), "content": content}
    return row


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def git(folder, *words, day=None):
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="a", GIT_COMMITTER_NAME="a",
               GIT_AUTHOR_EMAIL="a@localhost", GIT_COMMITTER_EMAIL="a@localhost")
    if day:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{day}T12:00:00"
    subprocess.run(["git", "-C", str(folder), *words], check=True, capture_output=True, env=env)


def make(home):
    """Write the computer under `home` and return its settings."""
    home = Path(home).resolve()
    books, people = home / "work" / "books", home / "work" / "people"
    people.mkdir(parents=True)
    books.mkdir(parents=True)
    git(books, "init", "-b", "main")
    for day in ("2026-12-18", "2026-12-20"):
        git(books, "commit", "--allow-empty", "-m", "step", day=day)

    projects = home / ".claude" / "projects"
    finance = projects / "-work-books"
    first = [
        line("2026-12-20", 0, "a1", kind="user", cwd=str(books)),
        # one answer in two lines: its usage counts once
        line("2026-12-20", 4, "a2", cwd=str(books), mid="m1", usage=(100, 200, 1000, 300), tools=[("t1", "Read")]),
        line("2026-12-20", 5, "a3", cwd=str(books), mid="m1", usage=(100, 200, 1000, 300), tools=[("t2", "Bash")]),
        line("2026-12-20", 15, "a4", cwd=str(books), usage=(0, 0, 3000, 0)),
    ]
    write(finance / "one.jsonl", first)
    write(finance / "one" / "subagents" / "agent-x.jsonl", [line("2026-12-20", 16, "s1", cwd=str(books), tools=[("t3", "Read")])])
    write(finance / "two.jsonl", [                                       # a fork of "one": its first lines are copies
        *first[:2],
        line("2026-12-10", 0, "b1", kind="user", cwd=str(books)),
        line("2026-12-10", 5, "b2", cwd=str(books), usage=(10, 20, 0, 0)),
    ])
    write(projects / "-work-people" / "three.jsonl", [
        line("2026-12-21", 0, "c1", kind="user", cwd=str(people)),
        line("2026-12-21", 7, "c2", cwd=str(people), model="model-small", usage=(60, 500, 0, 0)),
    ])
    os.utime(finance / "one.jsonl", (1_000_000, 1_000_000))              # the original is older than its fork

    (home / "cockpit.toml").write_text('github = true\n[[area]]\nname = "Finance"\nfolders = ["~/work/books"]\n'
                                       '[[area]]\nname = "Human Resources"\nfolders = ["~/work/people"]\n', encoding="utf-8")
    return config.load(home / "cockpit.toml", home=home)
