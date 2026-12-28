import json
import sys
import unittest

from cockpit import config
from cockpit.connectors import claude_code
from cockpit.model import check
from tests.made_up import HomeTest, by_name


class ClaudeCode(HomeTest):
    def read(self, **settings):
        found = config.Settings(home=self.home, folder=self.home, **settings)
        return check(claude_code.read(found))

    def test_empty_home(self):
        self.assertEqual(self.read()["nodes"], [])

    def test_three_projects(self):
        shop, books, site = (self.project(name) for name in ("shop", "books", "site"))
        log = self.session(shop, "s1", "Fix the basket", tool="Bash")
        self.subagent(log, "a1", agentType="Explore", description="Find the basket code")
        self.subagent(log, "a2", agentType="Explore", description="Read the tests", finished=True)
        self.subagent(log, "a3", agentType="Plan", description="A helper of the helper", parentAgentId="a1")
        self.session(books, "s2", "Close November")
        self.session(site, "s3", "New start page", age=3600)
        self.runs("s1", "busy")
        self.runs("s2", "idle")
        found = by_name(self.read())
        self.assertEqual({n for n, node in found.items() if node["kind"] == "area"}, {"shop", "books", "site"})
        self.assertEqual((found["Fix the basket"]["parent"], found["Fix the basket"]["state"]), ("shop", "working"))
        self.assertEqual(found["Fix the basket"]["detail"], "claude-example-1 · uses Bash")
        self.assertEqual(found["Fix the basket"]["numbers"], {"tokens in context": 1000})
        self.assertEqual((found["Close November"]["parent"], found["Close November"]["state"]), ("books", "idle"))
        self.assertEqual(found["New start page"]["state"], "done")
        self.assertEqual((found["Find the basket code"]["parent"], found["Find the basket code"]["state"]), (found["Fix the basket"]["id"], "working"))
        self.assertEqual(found["Read the tests"]["state"], "done")
        self.assertEqual(found["A helper of the helper"]["parent"], found["Find the basket code"]["id"])
        self.assertEqual((found["shop"]["state"], found["books"]["state"]), ("working", "idle"))

    def test_no_message_text_leaves(self):
        self.session(self.project("shop"), "s1", tool="Bash")
        self.runs("s1", "busy")
        self.assertNotIn("secret", json.dumps(self.read()))

    def test_titles_can_be_hidden(self):
        log = self.session(self.project("shop"), "abcdef", "Fix the basket")
        self.subagent(log, "a1", agentType="Explore", description="Find the basket code")
        text = json.dumps(self.read(show_titles=False))
        self.assertNotIn("basket", text)
        self.assertIn("Session abcd", text)

    def test_settings_name_an_area(self):
        self.session(self.project("work/invoices"), "s1", "Match payments")
        self.session(self.project("work/other"), "s2", "Something else")
        found = by_name(self.read(areas=[{"name": "Finance", "folders": [self.home / "work/invoices"]}, {"name": "Marketing", "folders": []}]))
        self.assertEqual(found["Match payments"]["parent"], "finance")
        self.assertEqual(found["Something else"]["parent"], "other")
        self.assertIn("Marketing", found)      # named by the settings: there without a session

    def test_skipped_folder_and_not_its_neighbour(self):
        for name in ("work/hr", "work/hr/pay", "work/hr-tools"):
            self.session(self.project(name), name.replace("/", "-"), "In " + name)
        found = by_name(self.read(skip=[self.home / "work/hr"]))
        self.assertEqual(set(found), {"hr-tools", "In work/hr-tools"})

    def test_a_link_and_its_folder_are_the_same(self):
        self.session(self.project("real/hr"), "s1", "Pay slips")
        (self.home / "link").symlink_to(self.home / "real")
        self.session(self.home / "link/hr", "s2", "Holidays")
        for name in ("real/hr", "link/hr"):
            with self.subTest(name):
                self.assertEqual(self.read(skip=[self.home / name])["nodes"], [])
                found = by_name(self.read(areas=[{"name": "People", "folders": [self.home / name]}]))
                self.assertEqual((found["Pay slips"]["parent"], found["Holidays"]["parent"]), ("people", "people"))

    def test_worktrees_belong_to_their_project(self):
        shop = self.project("shop")
        inside, beside = shop / ".claude/worktrees/red-fox", self.home / "shop-wt"
        self.write("shop-wt/.git", f"gitdir: {shop}/.git/worktrees/shop-wt\n")
        self.session(inside, "s1", "Inside")      # this folder is already gone
        self.session(beside, "s2", "Beside")
        found = by_name(self.read())
        self.assertEqual((found["Inside"]["parent"], found["Beside"]["parent"]), ("shop", "shop"))

    def test_old_things_go(self):
        shop = self.project("shop")
        self.session(shop, "s1", "Yesterday", age=2 * claude_code.DAY)
        self.session(self.project("attic"), "s2", "Long ago", age=60 * claude_code.DAY)
        self.session(self.home / "gone", "s3", "No folder")
        self.assertEqual(list(by_name(self.read())), ["shop"])

    def test_number_of_a_process_used_again(self):
        self.session(self.project("shop"), "s1", "Before the restart")
        self.runs("s1", "busy", started="Mon Jan 1 00:00:00 2024")
        self.runs("s2", "busy")
        self.assertEqual(by_name(self.read())["Before the restart"]["state"], "done")

    def test_without_session_files(self):
        shop = self.project("shop")
        self.session(shop, "s1", "Now")
        self.session(shop, "s2", "Earlier", age=3000)
        found = by_name(self.read())
        self.assertEqual((found["Now"]["state"], found["Earlier"]["state"]), ("working", "idle"))

    def test_desktop_app_says_who_started_whom(self):
        shop = self.project("shop")
        self.session(shop, "s1")
        self.session(shop, "s2")
        place = "Library/Application Support/Claude" if sys.platform == "darwin" else ".config/Claude"
        for app_id, sid, title, starter in (("local_1", "s1", "Manager", None), ("local_2", "s2", "Worker", {"sessionId": "local_1"})):
            self.write(f"{place}/claude-code-sessions/a/b/{app_id}.json", {"sessionId": app_id, "cliSessionId": sid, "cwd": str(shop), "title": title, "spawnedFrom": starter})
        found = by_name(self.read())
        self.assertEqual(found["Worker"]["parent"], found["Manager"]["id"])
        self.assertEqual(found["Manager"]["parent"], "shop")

    def test_broken_lines(self):
        path = self.session(self.project("shop"), "s1", "Fine")
        with path.open("a") as file:
            file.write('[1]\n{"type": "assistant", "message": {"content": "text"}}\n{"half')
        self.assertIn("Fine", by_name(self.read()))

    def test_one_odd_transcript_hides_nothing_else(self):
        shop = self.project("shop")
        self.session(shop, "s1", "Fine")
        odd = {"unreadable": None, "blank": {"type": "ai-title", "aiTitle": " "}, "textcount": {"type": "assistant", "message": {"usage": {"input_tokens": "9"}}},
               "nocount": {"type": "assistant", "message": {"usage": {"input_tokens": float("nan")}}}, "listtool": {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": []}]}}}
        for sid, row in odd.items():
            path = self.session(shop, sid, tool="Bash")
            if row is None:
                path.chmod(0)
            else:
                with path.open("a") as file:
                    file.write(json.dumps(row) + "\n")
        found = by_name(self.read())
        self.assertEqual(set(found), {"shop", "Fine", "Session blan", "Session text", "Session noco", "Session list"})
        self.assertEqual(found["Session list"]["detail"], "this session could not be read completely")


if __name__ == "__main__":
    unittest.main()
