"""Read the transcripts and the git projects into a small SQLite file. Definitions: metrics.toml.

Privacy: of a transcript line only its time, its ids, the model, the token counts and the names of
tools are used. Message text, titles, tool inputs and results never reach the database.
"""
import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

from cockpit.config import inside
from cockpit.connectors import claude_code

GAP = 15 * 60          # a longer pause between two lines is not active time
NAME = re.compile(r"[\w.:/@-]{1,100}")      # model and tool names; anything else counts as "other"
OTHER = "Other"        # the folder is gone and the settings name no area for it
TOKENS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")

SCHEMA = """
CREATE TABLE IF NOT EXISTS session_day (session_id TEXT, day TEXT, area TEXT, active_minutes REAL,
  tool_calls INTEGER, subagent_runs INTEGER, PRIMARY KEY (session_id, day));
CREATE TABLE IF NOT EXISTS session_day_model (session_id TEXT, day TEXT, model TEXT, input INTEGER,
  output INTEGER, cache_read INTEGER, cache_write INTEGER, PRIMARY KEY (session_id, day, model));
CREATE TABLE IF NOT EXISTS session_day_tool (session_id TEXT, day TEXT, tool TEXT, calls INTEGER,
  PRIMARY KEY (session_id, day, tool));
CREATE TABLE IF NOT EXISTS repo (id TEXT PRIMARY KEY, name TEXT, area TEXT, pr_status TEXT);
CREATE TABLE IF NOT EXISTS repo_day (repo_id TEXT, day TEXT, commits INTEGER, merged_prs INTEGER, PRIMARY KEY (repo_id, day));
CREATE TABLE IF NOT EXISTS collect_run (finished_at TEXT);
CREATE TABLE IF NOT EXISTS ask_cost (day TEXT, usd REAL);
-- where each session and project lies on disk, to forget it when its folder is skipped; `ask` cannot read it
CREATE TABLE IF NOT EXISTS place (id TEXT PRIMARY KEY, folder TEXT);
"""


def db_path(settings):
    return settings.home / ".local/share/agent-cockpit/measure.sqlite"


def connect(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def collect(settings, db=None, days=90, today=None):
    """Replace the rows of every session and project that can still be read; older rows stay."""
    today = today or date.today()
    conn = connect(db or db_path(settings))
    seen = {"lines": set(), "messages": set(), "tools": set()}      # a forked session repeats earlier lines
    transcripts = sorted(claude_code._transcripts(settings.home / ".claude" / "projects", settings), key=lambda pair: pair[1])
    roots, sessions = {}, 0
    with conn:
        for path, _ in transcripts:
            try:
                cwd = claude_code._first(path).get("cwd")
                area = _area(cwd, settings) if cwd else None
                if area is None:
                    continue
                _session(conn, path, area, seen)
                conn.execute("INSERT OR REPLACE INTO place VALUES (?,?)", (path.stem, claude_code.WORKTREE.sub("", str(cwd))))
            except OSError:      # deleted while it was read
                continue
            sessions += 1
            root = _root(cwd, settings)
            if root:
                roots[root] = _area(root, settings)
        since = (today - timedelta(days=days)).isoformat()
        for root, area in roots.items():
            _repo(conn, _key(root), root, area, since, settings)
        _forget(conn, settings)
        _name_repos(conn)
        conn.execute("INSERT INTO collect_run VALUES (?)", (datetime.now().astimezone().isoformat(timespec="seconds"),))
    conn.close()
    return {"sessions": sessions, "projects with git": len(roots)}


def _area(cwd, settings):
    """The area's name by the same rule as the map; None for a folder the settings leave out."""
    folder = Path(claude_code.WORKTREE.sub("", str(cwd)))
    if inside(folder, settings.skip):
        return None
    found = claude_code.area_of(cwd, settings)
    return found[1] if found else OTHER


def _root(cwd, settings):
    """The git project of a session, or None."""
    folder = Path(claude_code.WORKTREE.sub("", str(cwd)))
    if not folder.is_dir():
        return None
    root = claude_code._project(folder).resolve()      # one project, one key, however it was reached
    if not (root / ".git").exists() or inside(root, settings.skip):
        return None
    return root


def _key(root):
    """A project's key, the same from its first run on. It does not tell where the project is."""
    return hashlib.sha256(str(root).encode("utf-8", "surrogateescape")).hexdigest()[:12]


def _forget(conn, settings):
    """Delete what earlier runs collected from a folder that is in `skip` now."""
    for key, folder in conn.execute("SELECT id, folder FROM place").fetchall():
        if not inside(folder, settings.skip):
            continue
        for table in ("session_day", "session_day_model", "session_day_tool"):
            conn.execute(f"DELETE FROM {table} WHERE session_id = ?", (key,))
        conn.execute("DELETE FROM repo WHERE id = ?", (key,))
        conn.execute("DELETE FROM repo_day WHERE repo_id = ?", (key,))
        conn.execute("DELETE FROM place WHERE id = ?", (key,))


def _name_repos(conn):
    """A project is shown by its folder's name, with the parent's name when two are called the same."""
    roots = [(key, Path(folder)) for key, folder in conn.execute("SELECT repo.id, folder FROM repo JOIN place USING (id)")]
    names = [root.name for _, root in roots]
    for key, root in roots:
        name = root.name if names.count(root.name) == 1 else f"{root.parent.name}/{root.name}"
        conn.execute("UPDATE repo SET name = ? WHERE id = ?", (name, key))


def _lines(path, seen):
    """(time, line) of every line of one file that no other file had."""
    with open(path, encoding="utf-8", errors="replace") as file:
        for text in file:
            try:
                row = json.loads(text)
                at = datetime.fromisoformat(row["timestamp"]).astimezone()
            except (ValueError, KeyError, TypeError):
                continue
            uuid = row.get("uuid")
            if uuid:
                if uuid in seen["lines"]:
                    continue
                seen["lines"].add(uuid)
            yield at, row


def _session(conn, path, area, seen):
    sid = path.stem
    times, messages, tools, runs = [], {}, {}, []
    agents = sorted((path.parent / sid / "subagents").rglob("agent-*.jsonl"))
    for file in [path, *agents]:
        first = None
        for at, row in _lines(file, seen):
            times.append(at)
            first = first or at
            message = row.get("message")
            if row.get("type") != "assistant" or not isinstance(message, dict):
                continue
            model, used, mid = message.get("model"), message.get("usage"), message.get("id")
            day = at.date().isoformat()
            if isinstance(model, str) and not model.startswith("<") and isinstance(used, dict):
                counts = [used[k] if type(used.get(k)) is int else 0 for k in TOKENS]
                key = mid or (file, len(times))
                if key in messages:      # one answer comes as several lines that repeat its usage
                    messages[key][2] = [max(pair) for pair in zip(messages[key][2], counts)]
                elif key not in seen["messages"]:
                    messages[key] = [day, _name(model), counts]
            content = message.get("content")
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("id") not in seen["tools"]:
                    tools.setdefault(block.get("id"), (day, _name(block.get("name"))))
        if first and file != path:
            runs.append(first.date().isoformat())
    seen["messages"].update(messages)
    seen["tools"].update(tools)

    minutes = _active(times)
    known = conn.execute("SELECT area FROM session_day WHERE session_id = ? AND area != ?", (sid, OTHER)).fetchone()
    if area == OTHER and known:      # its folder is gone now, but an earlier run saw it
        area = known[0]
    for table in ("session_day", "session_day_model", "session_day_tool"):
        conn.execute(f"DELETE FROM {table} WHERE session_id = ?", (sid,))
    calls, tokens = {}, {}
    for day, tool in tools.values():
        calls[day, tool] = calls.get((day, tool), 0) + 1
    for day, model, counts in messages.values():
        tokens[day, model] = [a + b for a, b in zip(tokens.get((day, model), [0] * 4), counts)]
    conn.executemany("INSERT INTO session_day VALUES (?,?,?,?,?,?)",
                     [(sid, day, area, round(m, 2), sum(n for (d, _), n in calls.items() if d == day), runs.count(day))
                      for day, m in minutes.items()])
    conn.executemany("INSERT INTO session_day_model VALUES (?,?,?,?,?,?,?)", [(sid, *key, *counts) for key, counts in tokens.items()])
    conn.executemany("INSERT INTO session_day_tool VALUES (?,?,?,?)", [(sid, *key, n) for key, n in calls.items()])


def _name(value):
    return value if isinstance(value, str) and NAME.fullmatch(value) else "other"


def _active(times):
    """{day: minutes}: the pauses of at most GAP seconds between two lines of the same day, added up."""
    times = sorted(times)
    minutes = {at.date().isoformat(): 0 for at in times}
    for a, b in zip(times, times[1:]):
        gap = (b - a).total_seconds()
        if a.date() == b.date() and gap <= GAP:
            minutes[a.date().isoformat()] += gap / 60
    return minutes


def _run(words, root):
    try:
        done = subprocess.run(words, cwd=root, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def _repo(conn, key, root, area, since, settings):
    git = ["git", "-c", "core.fsmonitor=false", "-c", "log.showSignature=false"]
    log = _run([*git, "log", "--branches", "--remotes", f"--since={since} 00:00", "--date=format-local:%Y-%m-%d", "--format=%cd"], root)
    commits = {}
    for day in (log or "").split():
        commits[day] = commits.get(day, 0) + 1
    status, merged = _merged(git, root, since, settings)
    conn.execute("INSERT OR REPLACE INTO repo VALUES (?,?,?,?)", (key, root.name, area, status))
    conn.execute("INSERT OR REPLACE INTO place VALUES (?,?)", (key, str(root)))
    conn.execute("DELETE FROM repo_day WHERE repo_id = ? AND day >= ?", (key, since))
    conn.executemany("INSERT OR REPLACE INTO repo_day VALUES (?,?,?,?)",
                     [(key, day, commits.get(day, 0), merged.get(day, 0) if status == "ok" else None)
                      for day in sorted(set(commits) | set(merged)) if day >= since])


def _merged(git, root, since, settings):
    """(status, {day: merged pull requests}); status: ok, no_github or unavailable."""
    if "github.com" not in (_run([*git, "remote", "-v"], root) or ""):
        return "no_github", {}
    if not settings.github or not shutil.which("gh"):
        return "unavailable", {}
    out = _run(["gh", "pr", "list", "--state", "merged", "--limit", "1000", "--search", f"merged:>={since}", "--json", "mergedAt"], root)
    try:
        days = [datetime.fromisoformat(pr["mergedAt"]).astimezone().date().isoformat() for pr in json.loads(out)]
    except (ValueError, KeyError, TypeError):
        return "unavailable", {}
    return "ok", {day: days.count(day) for day in set(days)}
