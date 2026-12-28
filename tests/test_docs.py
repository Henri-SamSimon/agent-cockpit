"""The example in the documents is run as it stands there."""
import re
import unittest
from pathlib import Path

from cockpit import config, model
from cockpit.connectors import command
from tests.made_up import HomeTest

ROOT = Path(__file__).parent.parent


class DocsTest(HomeTest):
    def test_the_example_connector_works(self):
        for file in ("README.md", "docs/writing-a-connector.md"):
            text = (ROOT / file).read_text(encoding="utf-8")
            script = re.search(r"```sh\n(.*?)```", text, re.S).group(1)
            settings = next(block for block in re.findall(r"```toml\n(.*?)```", text, re.S) if "[[connector]]" in block)
            self.write("tickets.sh", script).chmod(0o755)
            loaded = config.load(self.write("cockpit.toml", settings), self.home)
            answer = model.check(command.read(loaded, loaded.connectors[0]))
            self.assertEqual(answer["nodes"][0]["name"], "Tickets", file)

    def test_links_to_files_lead_somewhere(self):
        for file in ("README.md", "docs/architecture.md", "docs/writing-a-connector.md"):
            for target in re.findall(r"\]\((?!http)([^)#]+)\)", (ROOT / file).read_text(encoding="utf-8")):
                self.assertTrue((ROOT / file).parent.joinpath(target).exists(), f"{file}: {target}")


if __name__ == "__main__":
    unittest.main()
