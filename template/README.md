# A small system of Claude Code sessions

Sessions that write code for you, with a second pair of eyes and a gate in front of `main`.

```mermaid
flowchart TD
    H([You]) <--> C[Cockpit session<br/>in this folder]
    C --> F[Manager: Finance<br/>areas/finance]
    C --> P[Manager: Human Resources<br/>areas/human-resources]
    F --> W[Worker<br/>one brief, own branch]
    P --> X[Worker<br/>one brief, own branch]
    W & X --> R{tools/review.py<br/>fresh critic}
    R -- FIX, rounds left --> W
    R -- PASS --> M{tools/merge.py<br/>tests on that commit}
    M -- all proven --> B[(main)]
    R -- STOP or no rounds left --> C
```

## The pieces

| File | What it does |
|---|---|
| `CLAUDE.md` | the three roles, who reports to whom, what waits for you |
| `areas/*/CLAUDE.md` | two example managers; copy one for your own area |
| `briefs/worker-brief.md` | what a worker must be told |
| `rules/` | how to write code, how work runs, how agents report |
| `hooks/guard.py` | refuses a push to `main`, a force push, a merge by hand, `rm -rf` and `sudo` |
| `tools/review.py` | a fresh `claude` judges the diff: PASS, FIX or STOP, a few rounds per branch |
| `tools/merge.py` | merges only a passed commit whose tests pass |
| `tools/gate.json` | the test command, the rounds, the critic's model and dollar limit |

## Start

1. Make this folder a git repository and commit everything.
2. Put your test command into `tools/gate.json`, for example `["python3", "-m", "unittest"]`. Until then
   nothing merges.
3. Start the cockpit session here (`claude`), and each manager in its own `areas/<area>/` folder. Each of these
   folders has a `.claude/settings.json` that switches the guard on. A new area needs that file too.
4. To see them on the map of Agent Cockpit, add to its `cockpit.toml`:

```toml
[[area]]
name = "Finance"
folders = ["<this folder>/areas/finance"]
```

## What this does not do

- The guard reads commands as text. A script or an alias gets around it. Protect `main` on your git host too.
- The verdict lies in a file inside `.git`. A session that means to cheat can write it. The gate stops mistakes
  and shortcuts, not an attacker on your own computer.
- The test command runs your branch's code on your computer, without a sandbox.
- The critic sees the brief and the diff, not the rest of the repository.
