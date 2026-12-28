"""A live map of the Claude Code sessions on this computer."""
import importlib
import importlib.util


def optional(name):
    """A module of the cockpit that may be left out, or None."""
    try:
        found = importlib.util.find_spec(name)
    except ModuleNotFoundError:      # its package is not there
        return None
    return importlib.import_module(name) if found else None
