import unittest
from pathlib import Path

from cockpit import config
from tests.made_up import HomeTest


class Config(HomeTest):
    def test_example_file_is_right(self):
        example = Path(config.__file__).parents[1] / "cockpit.toml.example"
        found = config.load(example, self.home)
        self.assertEqual(found.areas[0], {"name": "Frontend", "folders": [self.home / "code/app/frontend"]})
        text = example.read_text().replace('# [[', '[[')
        text = "\n".join(line[2:] if line.startswith("# ") and " = " in line and not line.startswith("# port =  ") else line for line in text.splitlines())
        everything = config.load(self.write("all.toml", text), self.home)      # the lines behind # are right too
        self.assertEqual((everything.port, everything.show_titles, everything.github), (8850, False, False))
        self.assertEqual((everything.machines[0]["ssh"], everything.connectors[0]["run"]), ("build-box", ["./tickets.sh"]))

    def test_one_clear_line_for_a_mistake(self):
        for text, word in (("colour = 1", "colour"), ("port = 'x'", "port"), ("[[area]]\nfolders = []", "name"), ("[[machine]]\nname = 'a'", "ssh"),
                           ("[[connector]]\ntype = 'web'", "type"), ("[[connector]]\ntype = 'command'\nname = 'a'\nrun = []", "run"), ("area = 3", "area"), ("x", "cockpit.toml")):
            with self.subTest(text=text), self.assertRaisesRegex(config.ConfigError, word):
                config.load(self.write("cockpit.toml", text), self.home)

    def test_inside_knows_links_and_whole_names(self):
        (self.home / "work/hr/pay").mkdir(parents=True)
        (self.home / "work/hr-tools").mkdir()
        (self.home / "link").symlink_to(self.home / "work")
        for folder, parent, answer in (("work/hr/pay", "work/hr", True), ("work/hr", "work/hr", True), ("work/hr", "link/hr", True), ("link/hr/pay", "work/hr", True),
                                       ("work/hr/gone", "link/hr", True), ("work/hr-tools", "work/hr", False), ("work", "work/hr", False)):
            with self.subTest(folder=folder, parent=parent):
                self.assertIs(config.inside(self.home / folder, [self.home / "elsewhere", self.home / parent]), answer)
        self.assertIs(config.inside(self.home, []), False)


if __name__ == "__main__":
    unittest.main()
