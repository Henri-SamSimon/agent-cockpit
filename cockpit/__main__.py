"""python3 -m cockpit [serve | demo | check | collect | ask | init]"""
import argparse
import sqlite3
import sys

if sys.version_info < (3, 11):      # before the other parts: they use `tomllib`, which is new in 3.11
    sys.exit("cockpit: this needs Python 3.11 or newer; here it is started with Python %d.%d" % sys.version_info[:2])

from cockpit import config, optional

OTHER = {"collect": ("cockpit.measure.cli", "count what the sessions did"),
         "ask": ("cockpit.measure.cli", "ask a question about the numbers"),
         "init": ("cockpit.template_init", "copy the rules, hooks and gates into a folder of yours")}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in OTHER:      # these parts read their own arguments
        module = optional(OTHER[argv[0]][0])
        if module is None:
            print(f"cockpit {argv[0]}: this part is not installed here", file=sys.stderr)
            return 1
        try:
            return module.main(argv if argv[0] != "init" else argv[1:])
        except (OSError, sqlite3.OperationalError) as error:      # mostly a folder that cannot be written
            print(f"cockpit {argv[0]}: {error}", file=sys.stderr)
            return 1

    parser = argparse.ArgumentParser(prog="python3 -m cockpit", description="A live map of your Claude Code sessions, on this computer only.",
                                     epilog="also: " + ", ".join(f"{name} ({what})" for name, (_, what) in OTHER.items()))
    parser.add_argument("command", nargs="?", default="serve", choices=["serve", "demo", "check"],
                        help="serve: your own map (default); demo: an invented software project; check: read everything once and say what was found")
    parser.add_argument("--config", help="the settings file (default: cockpit.toml in this folder, when it exists)")
    parser.add_argument("--port", type=int, help="the port of the page (default 8850)")
    args = parser.parse_args(argv)
    try:
        settings = config.load(args.config)
    except config.ConfigError as error:
        print(f"cockpit: {error}", file=sys.stderr)
        return 2
    settings.demo = args.command == "demo"
    settings.port = settings.port if args.port is None else args.port
    if not 1 <= settings.port <= 65535:
        print(f"cockpit: port {settings.port} does not exist; choose one from 1 to 65535", file=sys.stderr)
        return 2

    from cockpit import server
    return server.check(settings) if args.command == "check" else server.serve(settings)


if __name__ == "__main__":
    sys.exit(main())
