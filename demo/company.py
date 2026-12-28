"""An invented company, as a connector like any other. Every name and number here is made up.

What a session does over time stands in one short text per row, one sign for each STEP seconds, read again and again:
w = working, q = waits for an answer, i = idle, d = done, . = not there.
"""
import time

from cockpit.model import HUB

STEP = 12
STATE = {"w": "working", "q": "waiting", "i": "idle", "d": "done"}
OPUS, SONNET, HAIKU = "claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"

AREAS = [("finance", "Finance"), ("human-resources", "Human Resources"), ("marketing", "Marketing"), ("engineering", "Engineering")]

# id, parent, name, model, tool, tokens in context, over time
SESSIONS = [
    ("fin", "finance", "Finance manager", OPUS, "Agent", 84_000, "wwwwwwqwwwii"),
    ("fin-match", "fin", "Match invoices", SONNET, "Read", 61_000, "wwwwwwwwwwdd"),
    ("fin-cash", "fin", "Cash plan", SONNET, "Bash", 32_000, "iiiiwwwwwwii"),
    ("hr", "human-resources", "People manager", OPUS, "Read", 47_000, "iiwwwwiiiiii"),
    ("hr-start", "hr", "First week plan", SONNET, "Write", 28_000, "ddwwwwwqqddd"),
    ("mar", "marketing", "Marketing manager", OPUS, "WebSearch", 73_000, "iiiiiiiiwwww"),
    ("mar-news", "mar", "January newsletter", SONNET, "Edit", 39_000, "wwwwqqwwwwww"),
    ("eng", "engineering", "Engineering manager", OPUS, "Agent", 118_000, "wwwwwwwwwwqw"),
    ("eng-search", "eng", "Faster invoice search", SONNET, "Edit", 96_000, "wwwwwwwwwwww"),
    ("eng-zone", "eng", "Time zone in the reports", SONNET, "Bash", 54_000, "iiwwwwwwwiii"),
    ("eng-base", "eng", "Database upgrade", OPUS, "Read", 71_000, "wwwwiiiiddww"),
]
# parent, name, type, model, tool, over time
SUBAGENTS = [
    ("fin-match", "Read the bank", "Explore", HAIKU, "Read", "wwwwwwww...."),
    ("fin-match", "Check totals", "critic", SONNET, "Bash", "......wwwwdd"),
    ("hr-start", "Open points", "Explore", HAIKU, "Grep", "..wwwwdd...."),
    ("mar-news", "Check facts", "critic", SONNET, "WebFetch", "......wwwwww"),
    ("eng-search", "Slow queries", "general-purpose", SONNET, "Bash", "wwwwwwwwdd.."),
    ("eng-search", "Review", "critic", OPUS, "Read", "....wwwwwwww"),
    ("eng-zone", "Date fields", "Explore", HAIKU, "Grep", "...wwwwd...."),
]
GATE = [("brief", "Brief", "what done looks like"), ("build", "Build", "on a branch of its own"), ("tests", "Tests", "on the exact commit"),
        ("critic", "Critic", "a fresh reader looks for bugs"), ("merge", "Merge", "only through the gate"), ("live", "Live check", "or back to the last version")]
CHANGES = ["Faster invoice search", "Time zone in the reports"]
SCHEDULES = [("backup", "Nightly backup", "every day 02:00"), ("bank", "Fetch the bank lines", "every day 07:00"), ("links", "Check the links", "every 6 h"),
             ("report", "Weekly report", "Friday 16:00")]


def read(settings, now=None):
    now = time.time() if now is None else now
    step = int(now // STEP)
    nodes, links, busy = [], [], set()

    def at(row, plan, first):
        """(state, since when) of a row at this step."""
        sign, start = plan[step % len(plan)], step
        while start > step - len(plan) and plan[(start - 1) % len(plan)] == sign:
            start -= 1
        return STATE.get(sign), start * STEP - 60 * (first + 7 * row % 23)      # a row is a few minutes older than its step

    above = {id: parent for id, parent, *_ in SESSIONS}
    for row, (id, parent, name, model, tool, tokens, plan) in enumerate(SESSIONS):
        state, since = at(row, plan, 2)
        if state == "working":
            top = parent
            while top in above:
                top = above[top]
            busy.add(top)
        nodes.append({"id": id, "parent": parent, "kind": "session", "name": name, "state": state, "at": since,
                      "detail": model + (f" · uses {tool}" if state == "working" else ""), "numbers": {"tokens in context": tokens + step % 50 * 120}})
    for row, (parent, name, kind, model, tool, plan) in enumerate(SUBAGENTS):
        state, since = at(row, plan, 0)
        if state:
            nodes.append({"id": f"sub-{row}", "parent": parent, "kind": "subagent", "name": name, "state": state, "at": since,
                          "detail": f"{kind} · {model}" + (f" · uses {tool}" if state == "working" else "")})
    counts = {"finance": 41, "human-resources": 17, "marketing": 26, "engineering": 88}
    nodes += [{"id": id, "kind": "area", "name": name, "state": "working" if id in busy else "idle", "numbers": {"sessions in 30 days": counts[id]}} for id, name in AREAS]

    station, change = step // 2 % len(GATE), CHANGES[step // (2 * len(GATE)) % len(CHANGES)]
    nodes.append({"id": "gate", "kind": "gate", "name": "Merge gate", "state": "working", "detail": change})
    for place, (id, name, what) in enumerate(GATE):
        nodes.append({"id": "gate-" + id, "parent": "gate", "kind": "gate", "name": name, "state": "working" if place == station else "idle",
                      "detail": change if place == station else what})
    links += [{"from": "gate-" + a[0], "to": "gate-" + b[0]} for a, b in zip(GATE, GATE[1:])]

    nodes.append({"id": "schedules", "kind": "schedule", "name": "Schedules", "detail": f"{len(SCHEDULES)} start by themselves"})
    nodes += [{"id": "time-" + id, "parent": "schedules", "kind": "schedule", "name": name, "detail": when} for id, name, when in SCHEDULES]
    nodes.append({"id": "rules", "kind": "knowledge", "name": "Rules and hooks", "detail": "what every session must follow"})
    nodes.append({"id": "tickets", "kind": "custom", "name": "Tickets", "detail": "3 open, 1 new today"})
    for id, name, cpu, memory, swing in (("studio", "Studio", 34, 58, 17), ("build-box", "Build box", 12, 41, 40)):
        load = cpu + step * 7 % swing
        nodes.append({"id": id, "kind": "machine", "name": name, "state": "working" if load >= 25 else "idle", "numbers": {"Processor %": load, "Memory %": memory + step % 5}})

    links += [{"from": "schedules", "to": HUB, "label": "start work"}, {"from": "rules", "to": HUB, "label": "check each command"}, {"from": "tickets", "to": HUB, "label": "bring work"},
              {"from": HUB, "to": "studio", "label": "runs on"}, {"from": HUB, "to": "build-box", "label": "runs on"}, {"from": HUB, "to": "gate", "label": "sends changes"},
              {"from": "eng-search", "to": "gate", "label": "sends changes"}, {"from": "eng-zone", "to": "gate", "label": "sends changes"},
              {"from": "eng-search", "to": "build-box", "label": "runs tests on"}, {"from": "tickets", "to": "mar", "label": "bring work"}, {"from": "time-bank", "to": "fin-match", "label": "starts"}]
    return {"nodes": nodes, "links": links}
