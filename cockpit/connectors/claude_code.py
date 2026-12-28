"""Claude Code: areas, sessions and subagents, from the files Claude Code itself keeps under ~/.claude.

What is read, and what for:
  projects/<folder>/<session>.jsonl                 the transcript: folder, title, model, open tool, size of the context
  projects/<folder>/<session>/subagents/agent-*     the subagents of that session
  sessions/<pid>.json                               which sessions run now, and whether they work or wait
  the desktop app's claude-code-sessions/*.json     titles, and which session started which (only where the app exists)
These files are not a published interface, so every field may be missing. Message text is never kept.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

from cockpit.config import inside
from cockpit.connectors.run import RunError, run
from cockpit.model import check, slug

DAY = 86400
AREA_DAYS = 30          # a project without a session for longer is not shown, unless the settings name it
SESSION_HOURS = 24      # an ended session stays this long
AGENT_HOURS = 1         # an ended subagent stays this long
QUIET = 600             # a subagent that wrote nothing for so long has ended, even if nobody noted it
FRESH = 120             # for versions without sessions/: a transcript written this recently means "working"
HEAD, TAIL = 100_000, 200_000      # how much of a transcript is read from its two ends
WORKTREE = re.compile(r"/\.claude/worktrees/.*")
_kept = {}      # path -> (time of change, what was read), so an unchanged file is read once


def read(settings):
    now, base = time.time(), settings.home / ".claude"
    live, app = _live(base / "sessions"), _app_records(settings)
    areas, sessions = {}, {}
    for area in settings.areas:
        areas[slug(area["name"])] = {"name": area["name"], "count": 0, "at": 0}
    for path, changed in _transcripts(base / "projects", settings):
        if changed < now - AREA_DAYS * DAY:
            continue
        try:
            cwd = _first(path).get("cwd")
            area = area_of(cwd, settings) if cwd else None
        except (OSError, ValueError):      # not readable, or a folder that cannot exist: nobody can say where it belongs
            continue
        if area is None:
            continue
        row = areas.setdefault(area[0], {"name": area[1], "count": 0, "at": 0})
        row["count"] += 1
        row["at"] = max(row["at"], changed)
        if path.stem in (live or {}) or changed > now - SESSION_HOURS * 3600:
            sessions[path.stem] = {"path": path, "changed": changed, "area": area[0]}

    nodes = [{"id": id, "kind": "area", "name": a["name"], "state": "idle", "at": a["at"] or None, "numbers": {f"sessions in {AREA_DAYS} days": a["count"]}}
             for id, a in sorted(areas.items(), key=lambda pair: pair[1]["name"].lower())]
    of_app = {record.get("sessionId"): sid for sid, record in app.items()}      # the app's id of a chat -> Claude Code's id
    working = set()
    for sid, session in sessions.items():
        plain = {"id": "session:" + sid, "kind": "session", "name": "Session " + sid[:4], "state": _state(live, sid, session["changed"], now),
                 "at": session["changed"], "parent": session["area"]}
        try:
            record = app.get(sid, {})
            starter = of_app.get((record.get("spawnedFrom") or {}).get("sessionId"))
            if starter in sessions and starter != sid:
                plain["parent"] = "session:" + starter
            boxes = check({"nodes": _boxes(plain, session, sid, (record.get("title"), (live or {}).get(sid, {}).get("name")), now, settings)})["nodes"]
        except Exception:      # these files follow no published rule: one odd session must not hide the others
            boxes = [dict(plain, detail="this session could not be read completely")]
        nodes += boxes
        if any(box["state"] == "working" for box in boxes):
            working.add(session["area"])
    for node in nodes:
        if node["kind"] == "area" and node["id"] in working:
            node["state"] = "working"
    return {"nodes": nodes, "links": []}


def _boxes(plain, session, sid, names, now, settings):
    """The box of one session with all that its transcript tells, and the boxes of its subagents."""
    tail = _last(session["path"], session["changed"])
    detail = [tail.get("model"), f"uses {tail['tool']}" if plain["state"] == "working" and tail.get("tool") else ""]
    box = dict(plain, detail=" · ".join(filter(None, detail)), numbers={"tokens in context": tail["context"]} if tail.get("context") else {})
    if settings.show_titles:
        box["name"] = _title(names[0], tail.get("title"), names[1]) or box["name"]
    return [box] + _subagents(session["path"], sid, plain["state"], now, settings)


def _title(*found):
    """The first one that is a text with something in it."""
    return next((t for t in found if isinstance(t, str) and t.strip()), None)


def area_of(cwd, settings):
    """(id, name) of the area a folder belongs to: the one the settings name, else its project. None: not shown."""
    folder = Path(WORKTREE.sub("", str(cwd)))
    if inside(folder, settings.skip):
        return None
    named = [(len(os.path.realpath(f)), a["name"]) for a in settings.areas for f in a["folders"] if inside(folder, [f])]
    if named:
        name = max(named)[1]      # the deepest folder wins
        return slug(name), name
    if not folder.is_dir():      # a temporary folder, long gone
        return None
    root = _project(folder)
    if inside(root, settings.skip):
        return None
    name = "Home folder" if root == settings.home else root.name or "/"
    return slug(name), name


def _project(folder):
    """The top folder of the git project around `folder`; for a git worktree the project it was made from."""
    for at in (folder, *folder.parents):
        mark = at / ".git"
        if mark.is_dir():
            return at
        if mark.is_file():
            found = re.match(r"gitdir: (/.+)/\.git/worktrees/", _text(mark))
            return Path(found.group(1)) if found else at
    return folder


def _transcripts(projects, settings):
    """(path, time of change) of every transcript. Which ones the settings leave out is known only from the folder
    noted inside (`area_of`): in the names here "hr/tools" and "hr-tools" look the same."""
    for path in projects.glob("*/*.jsonl"):
        try:
            yield path, path.stat().st_mtime
        except OSError:      # deleted in between
            continue


def _live(folder):
    """{session id: its record} of the processes that still run; None when this Claude Code keeps no such files."""
    if not folder.is_dir():
        return None
    records = [r for r in map(_json, folder.glob("*.json")) if r.get("pid") and r.get("sessionId")]
    if not records:
        return {}
    try:
        lines = run(["ps", "-o", "pid=,lstart=", "-p", ",".join(str(r["pid"]) for r in records)], LC_ALL="C", TZ="UTC").splitlines()
    except RunError:      # none of them runs
        return {}
    started = {line.split(None, 1)[0]: " ".join(line.split()[1:]) for line in lines}
    live = {}
    for record in records:
        pid = str(record["pid"])
        noted = " ".join(str(record.get("procStart", "")).split())
        # after a restart of the computer another program can have the same number: then the start time differs
        if pid in started and (":" not in noted or noted == started[pid]):
            live[record["sessionId"]] = record
    return live


def _state(live, sid, changed, now):
    if live is not None and sid not in live:
        return "done"
    status = (live or {}).get(sid, {}).get("status")
    if status is None:
        return "working" if changed > now - FRESH else "idle"
    return {"idle": "idle", "waiting": "waiting"}.get(status, "working")


def _app_records(settings):
    """{Claude Code's session id: the desktop app's record}, without the folders the settings leave out."""
    place = "Library/Application Support/Claude" if sys.platform == "darwin" else ".config/Claude"
    found = {}
    for path in (settings.home / place / "claude-code-sessions").glob("*/*/local_*.json"):
        record = _cached(path, _app_record)
        if record.get("id") and not inside(record["cwd"], settings.skip):
            found[record["id"]] = record
    return found


def _app_record(path):
    record = _json(path)
    return {"id": record.get("cliSessionId"), "cwd": record.get("cwd") or "/", **{k: record.get(k) for k in ("sessionId", "title", "spawnedFrom")}}


def _subagents(transcript, sid, session_state, now, settings):
    nodes = []
    for path in (transcript.parent / sid / "subagents").rglob("agent-*.jsonl"):
        try:
            changed = path.stat().st_mtime
        except OSError:
            continue
        if changed < now - AGENT_HOURS * 3600:
            continue
        info = _json(path.with_suffix(".meta.json"))
        ended = info.get("finished") or changed < now - QUIET or session_state == "done"
        kind, title, above = _title(info.get("agentType")) or "subagent", _title(info.get("description")), info.get("parentAgentId")
        tail = _last(path, changed)
        detail = [kind if title and settings.show_titles else "", info.get("model") or tail.get("model"), f"uses {tail['tool']}" if tail.get("tool") and not ended else ""]
        nodes.append({"id": f"subagent:{sid}:{path.stem}", "kind": "subagent", "state": "done" if ended else "working", "at": changed,
                      "name": title if title and settings.show_titles else kind, "detail": " · ".join(filter(None, detail)),
                      "parent": f"subagent:{sid}:agent-{above}" if above else "session:" + sid})
    there = {n["id"] for n in nodes}
    for node in nodes:
        if node["parent"] not in there:      # its starter ended long ago
            node["parent"] = "session:" + sid
    return nodes


def _first(path):
    """The folder a transcript began in. It never changes, so it is read once."""
    if path not in _kept:
        with open(path, "rb") as file:
            lines = file.read(HEAD).split(b"\n")
        cwd = next((row["cwd"] for row in map(_row, lines) if isinstance(row.get("cwd"), str)), None)
        if cwd is None:
            return {}      # perhaps only just begun: look again next time
        _kept[path] = {"cwd": cwd}
    return _kept[path]


def _last(path, changed):
    """{"title", "model", "tool", "context"} from the end of a transcript."""
    return _cached(path, _tail, "tail")


def _tail(path):
    with open(path, "rb") as file:
        size = file.seek(0, 2)
        file.seek(max(0, size - TAIL))
        lines = file.read().split(b"\n")[1 if size > TAIL else 0:]
    found, open_calls = {}, {}
    for row in map(_row, lines):
        kind, message = row.get("type"), row.get("message")
        if kind == "custom-title" and row.get("customTitle") or kind == "ai-title" and row.get("aiTitle"):
            found["title"] = row.get("customTitle") or row["aiTitle"]
        if not isinstance(message, dict):
            continue
        blocks = [b for b in message.get("content") if isinstance(b, dict)] if isinstance(message.get("content"), list) else []
        if kind == "assistant":
            model, used = message.get("model"), message.get("usage")
            if isinstance(model, str) and not model.startswith("<"):      # "<synthetic>" is a note of the program itself
                found["model"] = model
            if isinstance(used, dict):
                found["context"] = sum(n for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens") if type(n := used.get(k)) is int)
            open_calls.update({b.get("id"): b.get("name") for b in blocks if b.get("type") == "tool_use"})
        for block in blocks:
            if block.get("type") == "tool_result":
                open_calls.pop(block.get("tool_use_id"), None)
    if open_calls:
        found["tool"] = str(list(open_calls.values())[-1])
    return found


def _cached(path, reader, what=""):
    try:
        changed = os.stat(path).st_mtime_ns
        if _kept.get((path, what), (0,))[0] != changed:
            _kept[path, what] = changed, reader(path)
        return _kept[path, what][1]
    except OSError:
        return {}


def _row(line):
    """One line of a transcript, or {} for a half-written one."""
    try:
        row = json.loads(line)
    except ValueError:
        return {}
    return row if isinstance(row, dict) else {}


def _json(path):
    return _row(_text(path))


def _text(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
