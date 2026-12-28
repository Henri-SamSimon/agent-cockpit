# Agent Cockpit

Agent Cockpit is one live map for a whole system of AI agents. In the middle is the cockpit. Around it are your areas,
and you choose what they are: the parts of one app (frontend, backend, tests), several projects side by side, or the
teams of a business. Under each area are its sessions and their subagents. Start with one computer, then add other
computers, your servers and your own tools. It finds the Claude Code sessions on your computer by itself. Anything else
connects with a small script.

It needs only Python, and comes with a small set of rules and gates to copy for your own agents.

![The map: a hub in the middle, four areas under it, sessions and subagents under the areas, two computers beside it](docs/home.png)

*The demo: a team of agents builds a recipe app. The project and every number in it are invented.*

## Quick start

You need Python 3.11 or newer. Nothing else is installed.

```bash
git clone https://github.com/Henri-SamSimon/agent-cockpit
```

```bash
cd agent-cockpit
```

```bash
python3 -m cockpit demo
```

Open http://localhost:8850 to see the invented project at work. For your own sessions, stop it with Ctrl-C and start:

```bash
python3 -m cockpit
```

## What you see

- **Hub, areas, sessions, subagents.** A subagent stands under the session that started it. With the Claude desktop
  app, a session also stands under the session that started it.
- **A turning blue outline means one thing: work goes on here now.** Everything else stands still. If your system
  asks for reduced motion, nothing turns.
- **Lines are real relations:** who started whom, what runs where, which box sends work to which.
- **A click opens a box.** The frames around it show where it stands; Escape goes one frame up.
- It works on a phone-sized window too: [picture](docs/phone.png).

![One area opened: its manager and three sessions inside, the merge gate and a computer beside it](docs/area.png)

## How it is built

```mermaid
flowchart LR
  F["~/.claude<br/>session files"] --> C1[claude_code]
  M[this computer] --> C2[machine]
  S[other computers] -- your ssh --> C3[ssh]
  L[launchd, cron, systemd] --> C4[schedules]
  G[your open pull requests] -- your gh --> C5[github]
  X[any program of yours] --> C6[command]
  C1 & C2 & C3 & C4 & C5 & C6 --> K{contract<br/>model.py}
  K --> V[server<br/>localhost]
  V --> P[one HTML page]
```

Each connector runs in its own thread and answers with the same small JSON. A connector that fails or is too slow
becomes a grey box with the reason; the rest of the map goes on. More in [docs/architecture.md](docs/architecture.md).

| Command | What it does |
|---|---|
| `python3 -m cockpit` | your map |
| `python3 -m cockpit demo` | the invented project |
| `python3 -m cockpit check` | reads everything once and says what was found or what failed |
| `python3 -m cockpit collect` | counts what the sessions did, for the page "Numbers"; run it again for newer numbers |
| `python3 -m cockpit ask "..."` | a question about these numbers in plain words (off until you switch it on) |
| `python3 -m cockpit init <folder>` | copies the rules and gates into a folder of yours |

## The numbers

`python3 -m cockpit collect` reads the transcripts and your git projects and saves counts in one SQLite file under
`~/.local/share/agent-cockpit/`: active minutes, tokens per model, tool calls, subagents, commits and merged pull
requests, per area. Message text and titles are not saved. The folder of each session and project is, so that the next
`collect` can delete what it had counted in a folder you have put into `skip` since. How each number is counted stands
in [cockpit/measure/metrics.toml](cockpit/measure/metrics.toml).

![The numbers of the demo: totals, active minutes per day, bars per area](docs/numbers.png)

`python3 -m cockpit ask "Which area used the most tokens this week?"` lets your own `claude` command write one read-only
query, runs it here, and prints the answer with the query. Numbers in the answer that are not in the result are named in
a warning. It costs what your `claude` costs, so it is off until `cockpit.toml` says:

```toml
[ask]
enabled = true
usd_per_day = 1.0        # it stops at this many dollars a day
```

## Settings

None are needed: without a settings file there is one area for each project that had a session in the last 30 days.
To name your own areas, copy `cockpit.toml.example` to `cockpit.toml`:

```toml
[[area]]
name = "Backend"
folders = ["~/code/app/backend", "~/code/app/database"]

[[machine]]
name = "build box"
ssh = "build-box"        # a name from your own ssh settings
```

An area can be a folder inside one repository. Commits and pull requests then count for the area that holds the top
folder of the repository; without one they stand under "Other".

The example file lists the settings. A misspelled setting stops the start with a message that names it.

## Connect anything

A connector is any program that prints JSON. Save this as `tickets.sh` next to `cockpit.toml` and make it executable
with `chmod +x tickets.sh`:

```sh
#!/bin/sh
cat <<END
{"nodes": [{"id": "tickets", "name": "Tickets", "kind": "service", "detail": "3 open"}],
 "links": [{"from": "tickets", "to": "hub", "label": "bring work"}]}
END
```

```toml
[[connector]]
type = "command"
name = "Tickets"
run = ["./tickets.sh"]
every = 60               # seconds
```

All fields are in [docs/writing-a-connector.md](docs/writing-a-connector.md).

## Safety

- **It only reads your sessions.** None is started, stopped or changed, and the page has no button that does. It writes
  only what you ask for: `collect` its database, `init` the copied files.
- **This computer only.** The server listens on localhost, does not start when that name leads to another computer, and
  refuses requests made under another name. But every user and every program on this computer can open the page: there
  is no login.
- **Your prompts and answers never reach the page.** It gets names, states, times, counts, model and tool names.
  Session titles are shown; `show_titles = false` hides them, and `skip` leaves whole folders out.
- **The map sends nothing about your sessions anywhere.** Two connectors use the network with programs you already
  have: `gh` asks GitHub for your own open pull requests, and `ssh` reads the load of
  the computers you list, none by default. `collect` also uses `gh`, for the dates of merged pull requests in your
  projects. `github = false` turns `gh` off in both.
- `ask` is different: it sends your question and the rows of the result, with area and project names, through your own
  `claude` command. It is off until you switch it on.
- A connector of yours runs with your rights. Only add programs you trust.

## The structure to copy

The folder [`template/`](template/) holds the working rules behind such a map: one cockpit session, a manager per area,
workers with a written brief, a guard hook, a fresh critic for each change, and a merge gate that lets only a reviewed
and tested commit through. `python3 -m cockpit init <folder>` copies it and never overwrites a file. If a
`.claude/settings.json` is there already, the guard stays off, and `init` prints what to add. Its own
[README](template/README.md) says how to start.

These gates stop mistakes and shortcuts. They do not stop a session that means to cheat:

- The guard reads the text of a command only. A script or an alias gets around it.
- The critic's verdict is a file inside `.git`. A session can forge it.
- The merge gate runs the tests of the branch on your computer, without a sandbox.

The full-size versions, with a second-model reviewer and the incidents that shaped them, are in
[agent-ops](https://github.com/Henri-SamSimon/agent-ops).

## Tests

```bash
python3 -m unittest discover -t . -s tests
```

They need no network and no Claude account: each test makes its own home folder with invented files.

## What it does not cover

- **Claude Code's files are not a published interface.** A new version can change them; then boxes or states can be
  missing until the connector is adapted.
- It was built and run on macOS. The Linux parts (systemd timers, `/proc`) are tested only with made-up output.
- Windows is not supported.
- It shows Claude Code only. Other agents need a connector.
- States are read from files, so they can be some seconds late. Older Claude Code versions keep no list of running
  sessions; there, "working" means that the transcript changed in the last two minutes.
- Two projects whose folders have the same name share one area, until the settings name them.
- Which session started which other session is known only from the Claude desktop app.

## My role

I designed the system this comes from and its rules: what the map has to show, what it must never show, how a change is
checked, and when it is refused. AI agents (Claude Code) wrote most of the code from written briefs. This repo is a
general version, written new, of the cockpit I use for my own work.

## License

MIT, see [LICENSE](LICENSE). Credits are in [NOTICE](NOTICE). This project is not affiliated with Anthropic; Claude and
Claude Code are names of Anthropic.
