"""Another computer over ssh: one command that only reads, with a time limit. Uses the ssh settings you already have."""
from cockpit.connectors import machine
from cockpit.connectors.run import RunError, run
from cockpit.model import slug

LIMIT = 15


def read(settings, entry):
    if entry["ssh"].startswith("-"):      # ssh would take it as an option
        raise ValueError("ssh must be the name of a computer")
    id = "machine:" + slug(entry["name"])
    try:
        text = run(["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", entry["ssh"], machine.COMMAND], LIMIT)
    except RunError as error:      # switched off or out of reach: the box stays, grey
        return {"nodes": [{"id": id, "kind": "machine", "name": entry["name"], "state": "off", "detail": str(error)}],
                "links": machine.answer(id, entry["name"], {}, "")["links"]}
    numbers = machine.parse(text)
    numbers.pop("name")
    return machine.answer(id, entry["name"], numbers, "over ssh")
