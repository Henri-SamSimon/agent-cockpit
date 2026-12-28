"""python3 -m cockpit init <folder>: copy the template into a folder of yours. It never overwrites a file."""
import argparse
import sys
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "template"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m cockpit init", description="Copy the rules, hooks and gates into a folder.")
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args(argv).folder
    if not TEMPLATE.is_dir():
        print(f"cockpit init: there is no template in {TEMPLATE}", file=sys.stderr)
        return 1
    failed, off = 0, []
    for source in sorted(TEMPLATE.rglob("*")):
        if not source.is_file() or "__pycache__" in source.parts or source.name == ".DS_Store":
            continue
        name = source.relative_to(TEMPLATE)
        target = folder / name
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "xb") as file:      # "x": fails when something with that name is there
                file.write(source.read_bytes())
            print(f"made  {name}")
        except FileExistsError:
            print(f"kept  {name} (something is there already)")
            if source.name == "settings.json" and not _has_guard(target):
                off.append((target, source.read_text(encoding="utf-8")))
        except OSError as error:
            print(f"cockpit init: {name}: {error.strerror}", file=sys.stderr)
            failed = 1
    if not failed:
        print(f"\nRead {folder / 'README.md'} next.")
    for target, wanted in off:
        print(f"\nThe guard is NOT switched on by {target}: that file was there already and was kept. Add this to it:\n{wanted}")
    return failed


def _has_guard(file):
    try:
        return "guard.py" in file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
