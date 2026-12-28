"""python3 -m cockpit collect | ask "a question" """
import argparse
import sys
from pathlib import Path

from cockpit import config
from cockpit.measure import ask, collect


def main(argv):
    parser = argparse.ArgumentParser(prog="python3 -m cockpit")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help in (("collect", "count what the sessions did"), ("ask", "ask a question about the numbers")):
        sub = commands.add_parser(name, help=help)
        sub.add_argument("--config", help="the settings file (default: cockpit.toml in this folder, when it exists)")
        sub.add_argument("--db", type=Path, help="the database (default: under ~/.local/share/agent-cockpit/)")
        if name == "ask":
            sub.add_argument("question")
        else:
            sub.add_argument("--days", type=int, default=90, help="how far back commits and pull requests are read (default 90)")
    args = parser.parse_args(argv)
    try:
        settings = config.load(args.config)
        if args.command == "collect":
            counts = collect.collect(settings, args.db, args.days)
            print(", ".join(f"{name}: {n}" for name, n in counts.items()))
            print(f"saved: {args.db or collect.db_path(settings)}")
            return 0
        result = ask.ask(args.question, settings, args.db)
    except (config.ConfigError, ask.AskError) as error:
        print(f"cockpit: {error}", file=sys.stderr)
        return 2
    print(result["answer"])
    if result["unverified"]:
        print("WARNING, not found in the rows: " + ", ".join(result["unverified"]))
    print("\nSQL: " + result["sql"])
    return 0
