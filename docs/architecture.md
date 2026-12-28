# How it is built

Python's standard library and one HTML page. No build step, no database for the map, no account.

| Part | Job |
|---|---|
| `cockpit/__main__.py` | the commands |
| `cockpit/config.py` | reads `cockpit.toml`; an unknown or wrong setting is an error with a name |
| `cockpit/connectors/` | one file for each thing that can be read |
| `cockpit/model.py` | the contract: checks each answer and joins them into one map |
| `cockpit/server.py` | one thread for each connector, one small web server |
| `cockpit/page.html` | asks for the map every 2 seconds and draws it |
| `cockpit/measure/` | the numbers: counts per area, questions |
| `demo/project.py` | the invented software project, as a connector |

## From a file to a box

1. Each connector is asked again after its own pause and its last answer is kept.
2. `model.check` keeps only the known fields of the answer. A wrong field refuses the answer and names the field.
3. `model.merge` joins the answers under the hub.
4. The page asks `/api/map`. When nothing changed, it leaves the page as it is.

The demo goes the same way: it replaces the connectors with one that invents its answer, and nothing else changes.

## When something breaks

A connector that fails, prints something else than the contract, or runs into its time limit shows one grey box with
the reason. The others are not touched. `python3 -m cockpit check` shows the same in the terminal.

## How the state of a session is found

- Claude Code keeps a small file for each running session, with its process number and whether it is busy. The process
  is checked too, with its start time, because a number can be given to another process later.
- Without a running process a session is "done" and stays for 24 hours; a subagent stays for one hour.
- The end of the transcript gives the title, the model, the open tool and the size of the context. The text of messages
  is not kept.
- A git worktree belongs to the project it was made from.

## What the server answers

`/`, `/api/map` and, when the numbers are installed, `/api/measure`. Every other path is a 404 and only GET is answered.
The `Host` line must name this computer (`localhost` or its number), so that a web page elsewhere cannot read the map through a name that
points to this computer. The page may load nothing from another place.
