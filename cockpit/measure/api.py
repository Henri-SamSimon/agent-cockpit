"""The numbers in the shape the page draws. `summary` reads your database, `demo` an invented one.

    {"from", "to", "note", "totals": [{"name", "value", "unit"}], "charts": [{"title", "unit", "rows": [{"name", "value"}]}]}

All of it covers the last 14 days; "this week" is the last 7 of them. A number that is not known is left out.
"""
import sqlite3
from datetime import date, timedelta

from cockpit.measure import collect

TOKENS = "input + output + cache_read + cache_write"


def summary(settings, db=None, today=None):
    today = today or date.today()
    path = db or collect.db_path(settings)
    if not path.exists():
        start = (today - timedelta(days=13)).isoformat()
        return {"from": start, "to": today.isoformat(), "note": "No numbers yet. Run python3 -m cockpit collect", "totals": [], "charts": []}
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return _summary(conn, today)
    finally:
        conn.close()


def _summary(conn, today):
    days = [(today - timedelta(days=back)).isoformat() for back in range(13, -1, -1)]
    window = {"start": days[0], "week": days[7], "end": days[-1]}

    def rows(sql):
        return conn.execute(sql, window).fetchall()

    active = rows("SELECT area, day, active_minutes, session_id, tool_calls, subagent_runs FROM session_day WHERE day BETWEEN :start AND :end")
    tokens = rows(f"SELECT area, m.day, model, {TOKENS} FROM session_day_model m JOIN session_day USING (session_id, day)"
                  " WHERE m.day BETWEEN :start AND :end")
    # a project GitHub did not answer for gives no pull requests: unknown, which is not zero
    merged = rows("SELECT area, day, COALESCE(merged_prs, 0) FROM repo LEFT JOIN repo_day ON repo_day.repo_id = repo.id"
                  " AND day BETWEEN :start AND :end WHERE pr_status = 'ok'")
    commits = rows("SELECT SUM(commits) FROM repo_day WHERE day BETWEEN :start AND :end")[0][0] or 0
    collected = rows("SELECT MAX(finished_at) FROM collect_run")[0][0]

    def total(name, value, unit=""):
        return {"name": name, "value": round(value), "unit": unit}

    this, before = "last 7 days", "7 days before"
    totals = []
    for label, chosen, column, unit in (("Active time", active, 2, "min"), ("Tokens", tokens, 3, "")):
        totals += [total(f"{label}, {this}", sum(r[column] for r in chosen if r[1] >= window["week"]), unit),
                   total(f"{label}, {before}", sum(r[column] for r in chosen if r[1] < window["week"]), unit)]
    totals += [total("Sessions, 14 days", len({r[3] for r in active})), total("Tool calls, 14 days", sum(r[4] for r in active)),
               total("Subagent runs, 14 days", sum(r[5] for r in active)), total("Commits, 14 days", commits)]
    charts = [{"title": "Active minutes per day", "unit": "min", "kind": "days",
               "rows": [{"name": d, "value": round(sum(r[2] for r in active if r[1] == d))} for d in days]},
              _chart("Active minutes per area", "min", [(r[0], r[2]) for r in active]),
              _chart("Tokens per area", "", [(r[0], r[3]) for r in tokens]),
              _chart("Tokens per model", "", [(r[2], r[3]) for r in tokens])]
    if merged:
        prs = sum(r[2] for r in merged)
        totals += [total(f"Merged pull requests, {this}", sum(r[2] for r in merged if (r[1] or "") >= window["week"])),
                   total(f"Merged pull requests, {before}", sum(r[2] for r in merged if r[1] and r[1] < window["week"]))]
        if prs:
            totals.append(total("Tokens per merged pull request, 14 days", sum(r[3] for r in tokens) / prs))
        per_area = _chart("Merged pull requests per area", "", [(r[0], r[2]) for r in merged])
        cost = [{"name": row["name"], "value": round(sum(r[3] for r in tokens if r[0] == row["name"]) / row["value"])}
                for row in per_area["rows"] if row["value"]]
        charts += [per_area, {"title": "Tokens per merged pull request, by area", "unit": "", "rows": cost}]
    note = f"Counted {collected[:16].replace('T', ' ')}" if collected else ""
    if not merged:
        note += " · Pull requests are not known (no GitHub project, or no gh)"
    return {"from": days[0], "to": days[-1], "note": note.strip(" ·"), "totals": totals, "charts": charts}


def _chart(title, unit, pairs):
    """The sum per name, largest first."""
    sums = {}
    for name, value in pairs:
        sums[name] = sums.get(name, 0) + value
    return {"title": title, "unit": unit,
            "rows": [{"name": n, "value": round(v)} for n, v in sorted(sums.items(), key=lambda p: (-p[1], p[0]))]}


def demo(today=None):
    """The same shape for the invented company of the demo. Every number is made up."""
    today = today or date.today()
    conn = sqlite3.connect(":memory:")
    conn.executescript(collect.SCHEMA)
    for size, area in enumerate(("Finance", "Human Resources", "Marketing", "Engineering"), start=1):
        repo = area.lower().replace(" ", "-")
        conn.execute("INSERT INTO repo VALUES (?,?,?,'ok')", (repo, repo, area))
        for back in range(14):
            day = (today - timedelta(days=back)).isoformat()
            busy = size * (5 + back * 3 % 4) + (3 if back < 7 else 0)
            sid = f"demo-{repo}-{back}"
            conn.execute("INSERT INTO session_day VALUES (?,?,?,?,?,?)", (sid, day, area, busy * 4.5, busy * 9, size + back % 2))
            for model, share in (("claude-opus", 1), ("claude-sonnet", 3), ("claude-haiku", 1)):
                conn.execute("INSERT INTO session_day_model VALUES (?,?,?,?,?,?,?)",
                             (sid, day, model, *(busy * share * n for n in (400, 900, 21000, 1800))))
            conn.execute("INSERT INTO repo_day VALUES (?,?,?,?)", (repo, day, size + back % 3, (size + back) % 3))
    conn.execute("INSERT INTO collect_run VALUES (?)", (f"{today.isoformat()}T08:00:00",))
    data = _summary(conn, today)
    conn.close()
    return data
