"""A made-up HOME for the tests, with files in the shape Claude Code writes them. Nothing here is a copy of a real one."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


class HomeTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()

    def write(self, path, text):
        path = self.home / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")
        return path

    def project(self, name):
        (self.home / name / ".git").mkdir(parents=True, exist_ok=True)
        return self.home / name

    def session(self, cwd, sid, title="", tool="", age=0):
        """A transcript; with `tool` one call is still open. Returns its path."""
        rows = [{"type": "user", "cwd": str(cwd), "message": {"role": "user", "content": "a secret question"}}]
        if title:
            rows.append({"type": "custom-title", "customTitle": title, "sessionId": sid})
        content = [{"type": "tool_use", "id": "t1", "name": tool, "input": {"command": "a secret command"}}] if tool else [{"type": "text", "text": "a secret answer"}]
        rows.append({"type": "assistant", "message": {"model": "claude-example-1", "content": content, "usage": {"input_tokens": 10, "cache_read_input_tokens": 990}}})
        encoded = "".join(c if c.isalnum() and c.isascii() else "-" for c in str(cwd))
        path = self.write(f".claude/projects/{encoded}/{sid}.jsonl", "\n".join(map(json.dumps, rows)) + "\n")
        self.make_older(path, age)
        return path

    def runs(self, sid, status, pid=None, started=None):
        """A session file of a process that runs: this test itself, unless told otherwise."""
        pid = pid or os.getpid()
        started = started or subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, env=dict(os.environ, LC_ALL="C", TZ="UTC")).stdout.strip()
        self.write(f".claude/sessions/{sid}.json", {"pid": pid, "sessionId": sid, "status": status, "procStart": started})

    def subagent(self, transcript, name, age=0, **info):
        folder = transcript.with_suffix("") / "subagents"
        path = self.write(folder / f"agent-{name}.jsonl", json.dumps({"type": "assistant", "message": {"model": "claude-example-2", "content": []}}) + "\n")
        self.write(folder / f"agent-{name}.meta.json", info)
        self.make_older(path, age)

    def make_older(self, path, seconds):
        at = path.stat().st_mtime - seconds
        os.utime(path, (at, at))


def by_name(answer):
    return {node["name"]: node for node in answer["nodes"]}
