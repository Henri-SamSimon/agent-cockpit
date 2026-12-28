"""Reads every connector in its own rhythm and serves one page on this computer only."""
import ipaddress
import json
import re
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cockpit import model, optional
from cockpit.connectors import claude_code, command, github, machine, schedules, ssh

HERE = "localhost"      # this computer only; `own_address` proves it before the start
PAGE = Path(__file__).with_name("page.html")
SLOW = 30      # seconds after which a connector without an answer is shown as "no answer"
FOLDERS = re.compile(r"(?<![\w/.])~?(?:/[^\s/]+)*/(?=[^\s/])")      # the folders in front of a file name
SAFE = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src data:; "
                                   "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}


class Source:
    """One connector and its last answer."""

    def __init__(self, name, read, every):
        self.name, self.read, self.every = name, read, every
        self.answer, self.problem, self.asked, self.took = None, "", None, 0

    def ask(self):
        """One reading. A failure never leaves this method: it becomes the text of a grey box."""
        self.asked = time.monotonic()
        try:
            self.answer, self.problem = model.check(self.read()), ""
        except Exception as error:      # a connector is somebody else's code
            text = error.strerror if isinstance(error, OSError) else str(error)
            self.answer, self.problem = None, text or type(error).__name__
        self.took, self.asked = time.monotonic() - self.asked, None

    def loop(self):
        while True:
            self.ask()
            time.sleep(self.every)

    def part(self):
        """The last answer, or one grey box with the reason why there is none."""
        asked = self.asked
        problem = self.problem or (f"no answer after {SLOW} seconds" if asked and time.monotonic() - asked > SLOW else "")
        if problem:
            problem = FOLDERS.sub("", problem)      # a full path can hold a name or a project; the terminal shows it (`check`)
            return {"nodes": [{"id": "problem:" + self.name, "kind": "custom", "name": self.name, "state": "off", "detail": problem[:model.LONGEST]}], "links": []}
        return self.answer or {"nodes": [], "links": []}


def sources(settings):
    """The connectors these settings ask for. The demo is one connector like any other."""
    if settings.demo:
        from demo import company
        return [Source("Demo", lambda: company.read(settings), 2)]
    found = [Source("Claude Code", lambda: claude_code.read(settings), 3),
             Source("This computer", lambda: machine.read(settings), 10),
             Source("Schedules", lambda: schedules.read(settings), 60)]
    if settings.github:
        found.append(Source("Pull requests", lambda: github.read(settings), 120))
    found += [Source(m["name"], lambda m=m: ssh.read(settings, m), 30) for m in settings.machines]
    found += [Source(c["name"], lambda c=c: command.read(settings, c), c["every"]) for c in settings.connectors]
    return found


def measuring():
    return optional("cockpit.measure.api")


class Cockpit:
    def __init__(self, settings):
        self.settings, self.sources = settings, sources(settings)

    def start(self):
        for source in self.sources:
            threading.Thread(target=source.loop, daemon=True).start()

    def map(self):
        data = model.merge([(s.name, s.part()) for s in self.sources], self.settings.hub_name)
        return dict(data, now=time.time(), demo=self.settings.demo, measure=measuring() is not None)

    def numbers(self):
        api = measuring()
        if api is None:
            return None
        return api.demo() if self.settings.demo else api.summary(self.settings)


def handler(cockpit):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            # A web page elsewhere can point its own name at this computer; the Host line tells it apart.
            if self.headers.get("Host", "").rsplit(":", 1)[0] not in (HERE, self.server.server_address[0]):
                return self.answer(403, "text/plain", b"this page answers only on localhost")
            try:
                if self.path == "/":
                    return self.answer(200, "text/html; charset=utf-8", PAGE.read_bytes())
                if self.path == "/api/map":
                    return self.json(cockpit.map())
                if self.path == "/api/measure" and (numbers := cockpit.numbers()) is not None:
                    return self.json(numbers)
            except Exception as error:
                print(f"cockpit: {self.path}: {type(error).__name__}: {error}", file=sys.stderr)
                return self.answer(500, "text/plain", b"this part could not be read; the terminal says why")
            self.answer(404, "text/plain", b"not here")

        def json(self, data):
            self.answer(200, "application/json", json.dumps(data).encode())

        def answer(self, status, kind, body):
            self.send_response(status)
            for name, value in dict(SAFE, **{"Content-Type": kind, "Content-Length": str(len(body))}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    return Handler


def own_address():
    """The IPv4 address of "localhost". An OSError when that name leads to another computer."""
    address = socket.getaddrinfo(HERE, None, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
    if not ipaddress.ip_address(address).is_loopback:
        raise OSError(f"{HERE} leads to {address}, which is not this computer")
    return address


def serve(settings):
    cockpit = Cockpit(settings)
    try:
        address = own_address()
    except OSError as error:
        print(f"cockpit: not started: {error}", file=sys.stderr)
        return 1
    try:
        server = ThreadingHTTPServer((address, settings.port), handler(cockpit))
    except OSError as error:
        print(f"cockpit: port {settings.port} cannot be used ({error.strerror}). Try --port {settings.port + 1}", file=sys.stderr)
        return 1
    server.daemon_threads = True
    cockpit.start()
    print(f"{'Demo with invented data' if settings.demo else 'Your map'}: http://localhost:{settings.port}  (stop with Ctrl-C)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    return 0


def check(settings):
    """Every connector once, one line each; 1 when one has a problem."""
    bad = 0
    for source in sources(settings):
        source.ask()
        bad += bool(source.problem)
        print(f"{'PROBLEM' if source.problem else 'ok':8}{source.name}: " + (source.problem or f"{len(source.answer['nodes'])} boxes, {source.took:.1f} s"))
    return 1 if bad else 0
