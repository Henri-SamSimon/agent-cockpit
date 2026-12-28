"""The connectors that run other programs, with made-up programs in PATH. No network, no real ssh, gh or crontab."""
import os
import plistlib
import unittest
from unittest import mock

from cockpit import config, server
from cockpit.connectors import command, github, machine, schedules, ssh
from cockpit.connectors.run import RunError
from tests.made_up import HomeTest, by_name

LINUX = """Linux
build-box
cpu  100 0 100 800 0 0 0 0 0 0
cpu  160 0 140 900 0 0 0 0 0 0
MemTotal:       16000000 kB
MemFree:         1000000 kB
MemAvailable:    4000000 kB
"""
MAC = """Darwin
Studio
10
16000000000
16000
cpu 250.0
Mach Virtual Memory Statistics: (page size of 16000 bytes)
Pages free:                                    1.
Pages wired down:                         100000.
Pages purgeable:                           50000.
"Translation faults":                         99.
Anonymous pages:                          350000.
Pages occupied by compressor:             100000.
"""


class Programs(HomeTest):
    def setUp(self):
        super().setUp()
        self.settings = config.Settings(home=self.home, folder=self.home)
        patch = mock.patch.dict(os.environ, {"PATH": f"{self.home}/bin:/usr/bin:/bin"})
        patch.start()
        self.addCleanup(patch.stop)

    def program(self, name, text):
        self.write("bin/" + name, "#!/bin/sh\n" + text).chmod(0o755)

    def prints(self, name, text):
        self.write(name + ".txt", text)
        self.program(name, f'cat "{self.home}/{name}.txt"')

    def test_this_computer(self):
        found = machine.read(self.settings)["nodes"][0]
        self.assertTrue(found["name"])
        self.assertEqual(set(found["numbers"]), {"Processor %", "Memory %"})

    def test_numbers_of_both_systems(self):
        self.assertEqual(machine.parse(LINUX), {"name": "build-box", "Processor %": 50, "Memory %": 75})
        self.assertEqual(machine.parse(MAC), {"name": "Studio", "Processor %": 25, "Memory %": 50})
        self.assertEqual(machine.parse("Linux\nbox\n"), {"name": "box"})

    def test_ssh(self):
        self.prints("ssh", LINUX)
        found = ssh.read(self.settings, {"name": "Build box", "ssh": "build-box"})["nodes"][0]
        self.assertEqual((found["id"], found["name"], found["state"], found["numbers"]["Memory %"]), ("machine:build-box", "Build box", "working", 75))

    def test_ssh_out_of_reach(self):
        self.program("ssh", "echo 'no route to host' >&2; exit 255")
        found = ssh.read(self.settings, {"name": "Build box", "ssh": "build-box"})["nodes"][0]
        self.assertEqual((found["state"], found["detail"]), ("off", "ssh ended with 255: no route to host"))
        with self.assertRaises(ValueError):
            ssh.read(self.settings, {"name": "x", "ssh": "-oProxyCommand=true"})

    def test_github(self):
        self.prints("gh", '[{"number": 7, "title": "Faster search", "repository": {"nameWithOwner": "example/shop"}, "isDraft": false, "updatedAt": "2026-01-02T03:04:05Z"}]')
        found = by_name(github.read(self.settings))
        self.assertEqual((found["Faster search"]["detail"], found["Faster search"]["state"]), ("example/shop 7", "waiting"))
        self.settings.show_titles = False
        self.assertIn("Pull request 7", by_name(github.read(self.settings)))

    def test_github_not_signed_in_is_no_box(self):
        self.program("gh", "exit 4")
        self.assertEqual(github.read(self.settings), {"nodes": []})
        self.program("gh", "exit 1")
        with self.assertRaises(RunError):
            github.read(self.settings)

    def test_schedules(self):
        self.prints("crontab", "# comment\nMAILTO=me\n*/5 * * * * KEY=secret /opt/tools/backup --token secret\n@daily tidy\n")
        self.prints("launchctl", "PID\tStatus\tLabel\n-\t1\tcom.example.report\n")
        self.prints("systemctl", "Id=sync.timer\nNextElapseUSecRealtime=Mon 2026-01-05 06:00:00 CET\nResult=success\n")
        jobs = {"report": {"StartCalendarInterval": {"Weekday": 1, "Hour": 7}}, "pulse": {"StartInterval": 300}, "always": {"KeepAlive": True}}
        for name, times in jobs.items():
            self.write(f"Library/LaunchAgents/{name}.plist", plistlib.dumps(dict(times, Label="com.example." + name, Program="secret")).decode())
        answer = schedules.read(self.settings)
        found = {name: (n["detail"], n["state"]) for name, n in by_name(answer).items()}
        self.assertEqual(found, {"Schedules": ("5 start by themselves", "failed"), "com.example.report": ("Monday 07:00", "failed"), "com.example.pulse": ("every 5 min", "idle"),
                                 "backup": ("cron */5 * * * *", "idle"), "tidy": ("cron @daily", "idle"), "sync": ("next Mon 2026-01-05 06:00:00 CET", "idle")})
        self.assertNotIn("secret", str(answer))

    def test_cron_shows_a_name_and_no_part_of_a_key(self):
        for line, name in (("KEY='abc SECRET' /x/job --token SECRET", "job"), ("PW=\"a b\" /x/tidy", "tidy"), ("KEY='abc SECRET /x/tidy", "job"),
                           ("/x/tidy;KEY=SECRET other", "job"), ("KEY=SECRET", "job"), ("/usr/bin/python3.12 /x/y.py", "python3.12")):
            with self.subTest(line):
                self.prints("crontab", f"0 5 * * * {line}\n")
                self.assertEqual([row["name"] for row in schedules.cron()], [name])

    def test_command_shows_up_on_the_map(self):
        self.write("tickets.sh", '#!/bin/sh\necho \'{"nodes": [{"id": "tickets", "name": "Tickets", "detail": "3 open"}]}\'\n').chmod(0o755)
        self.assertIn("Tickets", self.map_with(["./tickets.sh"]))

    def test_a_broken_command_is_a_grey_box(self):
        for words, reason in ((["./nothing.sh"], "./nothing.sh was not found"), (["echo", "hello"], "the program did not print JSON"),
                              (["echo", '{"nodes": [{"id": "a"}]}'], "node 'a': name must be a text")):
            box = self.map_with(words)["Mine"]
            self.assertEqual((box["state"], box["detail"], box["parent"]), ("off", reason, "hub"))

    def test_a_slow_command_is_stopped(self):
        with mock.patch.object(command, "LIMIT", 0.2):
            self.assertIn("no answer", self.map_with(["sleep", "5"])["Mine"]["detail"])

    def map_with(self, words):
        self.settings.connectors = [{"name": "Mine", "run": words, "every": 60}]
        cockpit = server.Cockpit(self.settings)
        cockpit.sources[-1].ask()
        return by_name(cockpit.map())


if __name__ == "__main__":
    unittest.main()
