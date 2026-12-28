# Writing a connector

A connector is a program that prints one JSON object. Any language works. This one is a shell script:

```sh
#!/bin/sh
cat <<END
{"nodes": [{"id": "tickets", "name": "Tickets", "kind": "service", "detail": "3 open"}],
 "links": [{"from": "tickets", "to": "hub", "label": "bring work"}]}
END
```

Name it in `cockpit.toml`. `run` is a list of words, not a shell line, and starts in the folder of `cockpit.toml`:

```toml
[[connector]]
type = "command"
name = "Tickets"
run = ["./tickets.sh"]
every = 60
```

`python3 -m cockpit check` says whether it works.

## A box: `nodes`

| Field | Needed | Meaning |
|---|---|---|
| `id` | yes | one word that no other box has; it stays the same each time |
| `name` | yes | what the box is called |
| `kind` | no | `area`, `session`, `subagent`, `machine`, `service`, `schedule`, `gate`, `knowledge`, `tool` or `custom` (default) |
| `state` | no | `working`, `waiting`, `idle` (default), `done`, `failed` or `off` |
| `parent` | no | the id of the box it stands in; without it: the hub |
| `detail` | no | one short line |
| `numbers` | no | names with numbers. A name that ends in ` %` is drawn as a bar, for example `{"Memory %": 61}` |
| `at` | no | a time in seconds since 1970; the page shows how long ago that was |

An area's id is its name in small letters with a hyphen for each gap: "Human Resources" is `human-resources`. With
`"parent": "human-resources"` a box stands in that area.

## A line: `links`

`from` and `to` are ids, `label` is one to four words. The id of the hub is `hub`. The home page draws the lines from and to
the hub. The others appear when you open one of the two boxes. A line to a box that is not there is left out.

Boxes with the same parent that are linked one after the other, without a gap, are drawn as stations of one way. The merge
gate in the demo does this (`demo/company.py`).

## When it goes wrong

A program that ends with an error, prints something else or needs longer than 20 seconds shows as a grey box with the
reason.

## In Python, inside this repo

Write `read(settings)` that returns the same object as a dict, and add one `Source` line in `cockpit/server.py`. Raise
`RunError` with a short sentence when there is nothing to show. `cockpit/connectors/github.py` is a small example.
