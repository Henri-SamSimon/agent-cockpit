"""A question in plain words -> your own `claude` writes read-only SQL -> we check and run it -> it words the answer.

Claude gets no tools. It sees metrics.toml, the table layout, your question and the result rows.
"""
import json
import os
import re
import sqlite3
import subprocess
import tempfile
import time
import tomllib
from datetime import date
from pathlib import Path

from cockpit.measure import collect

HERE = Path(__file__).parent
ROWS, SECONDS = 200, 5
PER_CALL = 0.50          # dollars one call may cost at most; also charged when the cost is unknown
ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
NUMBER = re.compile(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)(?:\s*(k|K|M|B|%|thousand|million|billion)(?![a-z]))?")
SCALE = {"k": 1e3, "K": 1e3, "thousand": 1e3, "M": 1e6, "million": 1e6, "B": 1e9, "billion": 1e9}


class AskError(Exception):
    """Why there is no answer. The text is for the reader."""


def options(settings):
    raw = settings.raw.get("ask", {})
    if not isinstance(raw, dict) or raw.get("enabled") is not True:
        raise AskError("ask is off. It uses your own `claude` command; switch it on in cockpit.toml:\n[ask]\nenabled = true")
    limit = raw.get("usd_per_day", 1.0)
    if type(limit) not in (int, float) or not 0 <= limit < 1000:
        raise AskError("[ask] usd_per_day must be a number of dollars")
    return float(limit), str(raw.get("model", "sonnet"))


def guarded(path, sql, today):
    """(columns, rows) of exactly one SELECT, on a read-only connection, within ROWS and SECONDS."""
    if not isinstance(sql, str) or not re.match(r"\s*(SELECT|WITH)\b", sql, re.I):
        raise AskError("only one SELECT is run")
    conn = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    end = time.monotonic() + SECONDS
    conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 100_000)
    conn.set_progress_handler(lambda: time.monotonic() > end, 1000)
    conn.set_authorizer(lambda action, a, b, *_: sqlite3.SQLITE_OK
                        if action in ALLOWED and a != "place" and b != "load_extension" else sqlite3.SQLITE_DENY)
    try:
        cursor = conn.execute(sql, {"today": today})
        rows = cursor.fetchmany(ROWS + 1)
    except (sqlite3.Error, sqlite3.Warning) as error:
        raise AskError(f"the SQL was not run: {error}") from None
    finally:
        conn.close()
    if len(rows) > ROWS:
        raise AskError(f"the SQL gave more than {ROWS} rows")
    return [d[0] for d in cursor.description], [list(r) for r in rows]


def _claude(prompt, model, budget):
    """One `claude -p` without tools. Returns the parsed reply of the command."""
    command = ["claude", "-p", "--model", model, "--tools", "", "--strict-mcp-config", "--no-session-persistence",
               "--output-format", "json", "--max-budget-usd", f"{budget:.2f}",
               "--system-prompt", "You turn questions into SQLite queries and short factual answers. Reply with one JSON object only."]
    with tempfile.TemporaryDirectory() as folder:
        try:
            done = subprocess.run(command, input=prompt, capture_output=True, text=True, timeout=300, cwd=folder,
                                  env=dict(os.environ, CLAUDE_CODE_DISABLE_CLAUDE_MDS="1"))
            reply = json.loads(done.stdout)
            return reply if isinstance(reply, dict) else {"is_error": True}
        except FileNotFoundError:
            raise AskError("the `claude` command was not found") from None
        except (OSError, ValueError, subprocess.SubprocessError):
            return {"is_error": True}


def _model(path, prompt, model, limit, today):
    """The JSON object Claude answered with. Its cost is written down first, whatever the answer is worth."""
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)
    conn.execute("BEGIN IMMEDIATE")      # nobody else books between the look at the day's sum and this booking
    spent = conn.execute("SELECT COALESCE(SUM(usd), 0) FROM ask_cost WHERE day = ?", (today,)).fetchone()[0]
    budget = min(PER_CALL, limit - spent)
    if budget < 0.01:
        conn.close()
        raise AskError(f"the limit of ${limit:.2f} per day is used up")
    row = conn.execute("INSERT INTO ask_cost VALUES (?, ?)", (today, budget)).lastrowid      # booked in full until known
    conn.execute("COMMIT")
    reply = _claude(prompt, model, budget)
    if isinstance(reply.get("total_cost_usd"), (int, float)):
        conn.execute("UPDATE ask_cost SET usd = ? WHERE rowid = ?", (reply["total_cost_usd"], row))
    conn.close()
    text = str(reply.get("result") or "")
    try:
        answer = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except ValueError:
        answer = None
    if reply.get("is_error") or not isinstance(answer, dict):
        raise AskError("claude gave no usable answer")
    return answer


def unverified(answer, rows, question):
    """Numbers in the answer that are neither in a row (rounded, or written as 1.2M) nor in the question."""
    known = [float(n.replace(",", "")) for n, _ in NUMBER.findall(question)]
    for value in (v for row in rows for v in row):
        if isinstance(value, (int, float)):
            known.append(abs(float(value)))
        elif isinstance(value, str):
            answer = answer.replace(value, " ")      # names and dates taken from the rows
    bad = []
    for number, unit in NUMBER.findall(answer):
        digits = float(number.replace(",", ""))
        scale = SCALE.get(unit, 1)
        near = 0.5 * 10 ** -len(number.partition(".")[2]) * scale + 1e-9
        found = any(abs(digits * scale - v) <= near or (unit == "%" and abs(digits - v * 100) <= near) for v in known)
        if not found:
            bad.append(number + unit)
    return bad


def ask(question, settings, db=None, today=None):
    """{"answer", "sql", "columns", "rows", "unverified"} or an AskError."""
    limit, model = options(settings)
    path = db or collect.db_path(settings)
    if not path.exists():
        raise AskError("there are no numbers yet: run `python3 -m cockpit collect` first")
    today = today or date.today().isoformat()
    examples = tomllib.loads((HERE / "questions.toml").read_text(encoding="utf-8"))["question"][:4]
    plan = _model(path, "\n".join([
        (HERE / "metrics.toml").read_text(encoding="utf-8"), "Tables:", collect.SCHEMA,
        "Examples:", *(f"{e['question']}\n{e['sql']}" for e in examples),
        f"Write one SQLite SELECT. Days are text YYYY-MM-DD; today is the parameter :today ({today}).",
        'Compute every number in the SQL. Reply {"sql": "..."} or, if the tables cannot answer it, {"cannot": "why"}.',
        f"Question: {question}"]), model, limit, today)
    if plan.get("cannot"):
        raise AskError(f"the numbers cannot answer this: {plan['cannot']}")
    columns, rows = guarded(path, plan.get("sql"), today)
    reply = _model(path, "\n".join([
        f"Question: {question}", "Result rows:", json.dumps({"columns": columns, "rows": rows}),
        "Answer in at most 3 plain sentences. Use only numbers that stand in the rows (rounding is fine).",
        'Reply {"answer": "..."}.']), model, limit, today)
    answer = str(reply.get("answer") or "")
    return {"answer": answer, "sql": plan["sql"], "columns": columns, "rows": rows, "unverified": unverified(answer, rows, question)}
