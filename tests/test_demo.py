import json
import unittest

from cockpit import config, model, server
from demo import company


class Demo(unittest.TestCase):
    def test_same_way_as_real_data_and_moving(self):
        settings = config.Settings(home=None, folder=None, demo=True)
        seen = set()
        for step in range(2 * 12):
            answer = model.check(company.read(settings, now=1_000_000 * company.STEP + step * company.STEP))
            found = model.merge([("Demo", answer)], "Cockpit")
            ids = {n["id"] for n in answer["nodes"]}
            self.assertEqual(len(ids), len(answer["nodes"]))
            self.assertTrue(all(n.get("parent", model.HUB) in ids | {model.HUB} for n in answer["nodes"]))
            self.assertEqual(len(found["links"]), len(answer["links"]), "a link without one of its ends")
            self.assertEqual({n["name"] for n in answer["nodes"] if n["kind"] == "area"}, {"Finance", "Human Resources", "Marketing", "Engineering"})
            seen.add(json.dumps([(n["id"], n["state"]) for n in answer["nodes"]]))
        self.assertGreater(len(seen), 10)

    def test_the_demo_reads_nothing_else(self):
        self.assertEqual([s.name for s in server.sources(config.Settings(home=None, folder=None, demo=True))], ["Demo"])


if __name__ == "__main__":
    unittest.main()
