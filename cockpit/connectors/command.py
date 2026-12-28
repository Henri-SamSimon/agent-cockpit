"""Any program that prints the contract as JSON."""
import json

from cockpit.connectors.run import run
from cockpit.model import ContractError

LIMIT = 20


def read(settings, entry):
    text = run(entry["run"], LIMIT, cwd=settings.folder)
    try:
        return json.loads(text)
    except ValueError:
        raise ContractError("the program did not print JSON") from None
