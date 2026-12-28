"""What starts by itself: launchd (macOS), cron, systemd user timers. Names and times only, never the command line."""
import os
import plistlib
import re
import shlex
import shutil

from cockpit.connectors.run import RunError, run
from cockpit.model import HUB

DAYS = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def read(settings):
    rows = launchd(settings.home) + cron() + systemd()
    if not rows:
        return {"nodes": []}
    head = {"id": "schedule:all", "kind": "schedule", "name": "Schedules", "detail": f"{len(rows)} start by themselves",
            "state": "failed" if any(r["state"] == "failed" for r in rows) else "idle"}
    return {"nodes": [head] + [dict(r, kind="schedule", parent="schedule:all") for r in rows], "links": [{"from": "schedule:all", "to": HUB, "label": "start work"}]}


def launchd(home):
    """The jobs in ~/Library/LaunchAgents that have a time, with how the last run ended."""
    files, ended = sorted((home / "Library/LaunchAgents").glob("*.plist")), {}
    if files and shutil.which("launchctl"):
        try:
            for line in run(["launchctl", "list"]).splitlines()[1:]:
                pid, status, label = line.split("\t", 2)
                ended[label] = (pid != "-", status)
        except (RunError, ValueError):
            pass      # the names and times are still right
    rows = []
    for file in files:
        try:
            job = plistlib.loads(file.read_bytes())
            when, label = _launchd_time(job), str(job.get("Label") or file.stem)
        except Exception:      # not a readable plist: launchd does not start it either
            continue
        if when:
            runs, status = ended.get(label, (False, "0"))
            rows.append({"id": "launchd:" + label, "name": label, "detail": when, "state": "working" if runs else "idle" if status == "0" else "failed"})
    return rows


def _launchd_time(job):
    every = job.get("StartInterval")
    if every:
        return f"every {every // 3600} h" if every % 3600 == 0 else f"every {every // 60} min" if every % 60 == 0 else f"every {every} s"
    times = job.get("StartCalendarInterval")
    if not times:
        return ""
    times = [times] if isinstance(times, dict) else times
    first = times[0]
    if "Hour" in first:
        text = f"{first['Hour']:02d}:{first.get('Minute', 0):02d}"
    else:
        text = f"every hour at :{first['Minute']:02d}" if "Minute" in first else "every minute"
    if "Weekday" in first:
        text = DAYS[first["Weekday"]] + " " + text
    elif "Day" in first:
        text = f"day {first['Day']} of the month, {text}"
    return text + (f" and {len(times) - 1} more" if len(times) > 1 else "")


def cron():
    if not shutil.which("crontab"):
        return []
    try:
        text = run(["crontab", "-l"])
    except RunError:      # nobody has set one up
        return []
    rows = []
    for number, line in enumerate(text.splitlines(), 1):
        found = re.match(r"\s*(@\w+|(?:[\d*][^\s=]*\s+){4}[^\s=]+)\s+(.+)", line)
        if not found:
            continue
        # only the program's own name: the rest of the line can hold paths or a key
        try:
            program = os.path.basename(next((w for w in shlex.split(found.group(2)) if not re.match(r"\w+=", w)), ""))
        except ValueError:      # a quote that never ends
            program = ""
        rows.append({"id": f"cron:{number}", "name": program if re.fullmatch(r"[\w.+-]+", program) else "job", "detail": "cron " + found.group(1), "state": "idle"})
    return rows


def systemd():
    if not shutil.which("systemctl"):
        return []
    try:
        text = run(["systemctl", "--user", "show", "*.timer", "--property=Id,NextElapseUSecRealtime,Result"])
    except RunError:      # no user services here
        return []
    rows = []
    for block in text.split("\n\n"):
        unit = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if unit.get("Id"):
            rows.append({"id": "systemd:" + unit["Id"], "name": unit["Id"].removesuffix(".timer"), "detail": "next " + (unit.get("NextElapseUSecRealtime") or "not set"),
                         "state": "idle" if unit.get("Result", "success") == "success" else "failed"})
    return rows
