"""The settings. Everything is optional: without a `cockpit.toml` the cockpit shows what it finds by itself."""
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

KNOWN = {"port", "show_titles", "github", "skip", "hub", "area", "machine", "connector", "measure", "ask"}


class ConfigError(ValueError):
    """A setting that cannot be used. The text names it."""


@dataclass
class Settings:
    home: Path
    folder: Path                    # where cockpit.toml lies; commands of connectors run there
    hub_name: str = "Cockpit"
    port: int = 8850
    show_titles: bool = True        # False: sessions and subagents show their kind, not their title
    github: bool = True             # False: never ask `gh`
    skip: list = field(default_factory=list)          # folders whose sessions are never read
    areas: list = field(default_factory=list)         # [{"name", "folders": [Path]}]
    machines: list = field(default_factory=list)      # [{"name", "ssh"}]
    connectors: list = field(default_factory=list)    # [{"type": "command", "name", "run": [...], "every"}]
    demo: bool = False
    raw: dict = field(default_factory=dict)           # the whole file, for the tables of the measuring


def load(path=None, home=None):
    """The settings from `path`, or from cockpit.toml in the current folder when it exists."""
    home = Path(home or Path.home())
    file = Path(path) if path else Path("cockpit.toml")
    if not file.exists():
        if path:
            raise ConfigError(f"{file} does not exist")
        return Settings(home=home, folder=Path.cwd())
    try:
        raw = tomllib.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ConfigError(f"{file}: {error}") from None
    unknown = sorted(set(raw) - KNOWN)
    if unknown:
        raise ConfigError(f"{file}: unknown setting {unknown[0]!r}")

    def folders(paths, where):
        return [_folder(p, home, file) for p in _is(paths, list, where)]

    areas = [{"name": _need(a, "name", str, "area"), "folders": folders(a.get("folders", []), "folders")} for a in _rows(raw, "area")]
    machines = [{"name": _need(m, "name", str, "machine"), "ssh": _need(m, "ssh", str, "machine")} for m in _rows(raw, "machine")]
    connectors = []
    for row in _rows(raw, "connector"):
        if row.get("type") != "command":
            raise ConfigError('connector: type must be "command"')
        run = _need(row, "run", list, "connector")
        if not run or not all(isinstance(word, str) for word in run):
            raise ConfigError('connector: run must be a list of words, like ["./tickets.sh"]')
        every = _is(row.get("every", 60), int, "every")
        connectors.append({"name": _need(row, "name", str, "connector"), "run": run, "every": max(2, every)})
    return Settings(
        home=home, folder=file.resolve().parent, raw=raw, areas=areas, machines=machines, connectors=connectors,
        hub_name=_is(_is(raw.get("hub", {}), dict, "hub").get("name", "Cockpit"), str, "hub name"),
        port=_is(raw.get("port", 8850), int, "port"), show_titles=_is(raw.get("show_titles", True), bool, "show_titles"),
        github=_is(raw.get("github", True), bool, "github"), skip=folders(raw.get("skip", []), "skip"))


def inside(folder, parents):
    """Whether `folder` is one of `parents` or lies in one. Links are followed, and only whole folder names count."""
    folder = Path(os.path.realpath(folder))
    return any(folder.is_relative_to(os.path.realpath(parent)) for parent in parents)


def _folder(text, home, file):
    text = _is(text, str, "a folder")
    if text == "~" or text.startswith("~/"):
        return home / text[2:]
    return file.resolve().parent / text


def _rows(raw, key):
    rows = _is(raw.get(key, []), list, f"[[{key}]]")
    return [_is(row, dict, f"[[{key}]]") for row in rows]


def _need(row, key, kind, where):
    if key not in row:
        raise ConfigError(f"{where}: {key} is missing")
    return _is(row[key], kind, f"{where}: {key}")


def _is(value, kind, name):
    if type(value) is not kind:
        raise ConfigError(f"{name} must be of type {kind.__name__}")
    return value
