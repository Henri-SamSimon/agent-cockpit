"""The server for real, on a free port of this computer, with the demo behind it."""
import http.client
import ipaddress
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from cockpit import __main__, config, server
from tests.made_up import HomeTest


class ServerTest(HomeTest):
    def setUp(self):
        super().setUp()
        settings = config.load(None, self.home)
        settings.demo = True
        self.cockpit = server.Cockpit(settings)
        for source in self.cockpit.sources:
            source.ask()
        web = ThreadingHTTPServer((server.own_address(), 0), server.handler(self.cockpit))
        threading.Thread(target=web.serve_forever, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        self.port = web.server_port

    def get(self, path, host=server.HERE, method="GET"):
        line = http.client.HTTPConnection(server.own_address(), self.port, timeout=5)
        self.addCleanup(line.close)
        line.request(method, path, headers={"Host": host})
        answer = line.getresponse()
        return answer, answer.read()

    def test_page_and_map(self):
        answer, page = self.get("/")
        self.assertEqual(answer.status, 200)
        self.assertIn(b"<title>Agent Cockpit</title>", page)
        self.assertIn("default-src 'none'", answer.headers["Content-Security-Policy"])
        answer, text = self.get("/api/map")
        data = json.loads(text)
        self.assertTrue(data["demo"])
        self.assertIn("Finance", [n["name"] for n in data["nodes"]])

    def test_page_loads_nothing_from_elsewhere(self):
        text = server.PAGE.read_text(encoding="utf-8").replace("http://www.w3.org/2000/svg", "")
        self.assertNotIn("http://", text)
        self.assertNotIn("https://", text)

    def test_other_names_are_refused(self):
        self.assertEqual(self.get("/api/map", host="elsewhere.example")[0].status, 403)
        for host in ("localhost:8850", f"{server.own_address()}:8850"):
            self.assertEqual(self.get("/api/map", host=host)[0].status, 200)

    def test_nothing_else_is_served(self):
        for path in ("/cockpit.toml", "/../README.md", "/api"):
            self.assertEqual(self.get(path)[0].status, 404)
        self.assertEqual(self.get("/api/map", method="POST")[0].status, 501)

    def test_numbers(self):
        with mock.patch.object(server, "measuring", return_value=None):
            self.assertEqual(self.get("/api/measure")[0].status, 404)
            self.assertFalse(json.loads(self.get("/api/map")[1])["measure"])
        with mock.patch.object(server, "measuring", return_value=mock.Mock(demo=lambda: {"charts": []})):
            self.assertEqual(json.loads(self.get("/api/measure")[1]), {"charts": []})

    def test_error_text_stays_in_the_terminal(self):
        with mock.patch.object(self.cockpit, "map", side_effect=ValueError("a private path")), redirect_stderr(io.StringIO()):
            answer, text = self.get("/api/map")
        self.assertEqual(answer.status, 500)
        self.assertNotIn(b"private", text)

    def test_no_full_path_on_the_page(self):
        for error in (PermissionError(13, "Permission denied", "/data/example/My diary/notes"), ValueError("cannot read '/data/example/diary/notes': odd"),
                      ValueError("Identity file ~/keys/diary/notes not accessible")):
            source = server.Source("Mine", mock.Mock(side_effect=error), 1)
            source.ask()
            detail = source.part()["nodes"][0]["detail"]
            with self.subTest(detail):
                self.assertRegex(detail, "Permission denied|notes")
                self.assertNotRegex(detail, "example|keys|diary")

    def test_a_port_that_does_not_exist(self):
        for port in (0, 65536, 99999, -1):
            with self.subTest(port), redirect_stderr(io.StringIO()) as said:
                self.assertEqual(__main__.main(["demo", "--port", str(port)]), 2)
                self.assertEqual(said.getvalue(), f"cockpit: port {port} does not exist; choose one from 1 to 65535\n")

    def test_the_page_keeps_names_apart_from_javascripts_own(self):
        # a folder can be called "constructor"; an object made with {} knows that word already
        text = server.PAGE.read_text(encoding="utf-8")
        self.assertRegex(text, r"nodes = Object\.assign\(Object\.create\(null\)")
        self.assertRegex(text, r"kids = Object\.create\(null\)")

    def test_serves_this_computer_only(self):
        with mock.patch.object(server, "ThreadingHTTPServer", side_effect=OSError(48, "in use")) as web, redirect_stderr(io.StringIO()) as said:
            self.assertEqual(server.serve(self.cockpit.settings), 1)
        self.assertTrue(ipaddress.ip_address(web.call_args.args[0][0]).is_loopback)
        self.assertIn("--port", said.getvalue())

    def test_does_not_start_when_localhost_is_another_computer(self):
        every = str(ipaddress.IPv4Address(0))      # the address that means "listen to everybody"
        elsewhere = [(None, None, None, "", (every, 0))]
        with mock.patch.object(server.socket, "getaddrinfo", return_value=elsewhere), \
                mock.patch.object(server, "ThreadingHTTPServer") as web, redirect_stderr(io.StringIO()) as said:
            self.assertEqual(server.serve(self.cockpit.settings), 1)
        web.assert_not_called()
        self.assertIn("not this computer", said.getvalue())


class CommandLine(unittest.TestCase):
    def test_missing_part_says_so(self):
        with mock.patch.object(__main__, "optional", return_value=None), redirect_stderr(io.StringIO()) as said:
            self.assertEqual(__main__.main(["collect"]), 1)
        self.assertIn("not installed", said.getvalue())

    def test_a_database_that_cannot_be_written(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, HOME=folder):
            closed = Path(folder, "closed")
            closed.mkdir()
            closed.chmod(0o500)
            for db in (closed / "a.sqlite", closed / "new/a.sqlite"):
                with self.subTest(db.name), redirect_stderr(io.StringIO()) as said:
                    self.assertEqual(__main__.main(["collect", "--db", str(db)]), 1)
                    self.assertEqual(len(said.getvalue().splitlines()), 1)
            closed.chmod(0o700)

    def test_an_older_python_gets_one_sentence(self):
        code = "import sys, runpy; sys.version_info = (3, 9, 6); sys.modules['tomllib'] = None; runpy.run_module('cockpit', run_name='__main__')"
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=server.PAGE.parents[1])
        self.assertEqual((done.returncode, done.stderr), (1, "cockpit: this needs Python 3.11 or newer; here it is started with Python 3.9\n"))


if __name__ == "__main__":
    unittest.main()
