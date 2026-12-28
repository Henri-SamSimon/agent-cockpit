import unittest

from cockpit.model import ContractError, check, merge, slug


def node(id, **more):
    return dict({"id": id, "name": id}, **more)


class Check(unittest.TestCase):
    def test_keeps_only_known_fields(self):
        found = check({"nodes": [node("a", prompt="private", at=5, numbers={"tokens": 1})]})
        self.assertEqual(found["nodes"], [{"id": "a", "name": "a", "kind": "custom", "state": "idle", "at": 5, "numbers": {"tokens": 1}}])

    def test_says_what_is_wrong(self):
        for bad, word in (([], "nodes"), ({"nodes": [{}]}, "id"), ({"nodes": [node("a", state="busy")]}, "state"), ({"nodes": [node("a", kind="x")]}, "kind"),
                          ({"nodes": [node("a", numbers={"n": "1"})]}, "numbers"), ({"nodes": [node("a", numbers={"n": float("nan")})]}, "numbers"),
                          ({"nodes": [node("a", at="now")]}, "at"), ({"nodes": [], "links": [{"from": "a"}]}, "to")):
            with self.subTest(bad=bad), self.assertRaisesRegex(ContractError, word):
                check(bad)

    def test_long_and_broken_lines(self):
        found = check({"nodes": [node("a", detail="two\nlines " + "x" * 500)]})["nodes"][0]
        self.assertTrue(found["detail"].startswith("two lines"))
        self.assertEqual(len(found["detail"]), 160)


class Merge(unittest.TestCase):
    def test_everything_hangs_under_the_hub(self):
        found = merge([("one", check({"nodes": [node("a"), node("b", parent="a"), node("c", parent="nobody"), node("x", parent="y"), node("y", parent="x")],
                                      "links": [{"from": "a", "to": "b"}, {"from": "a", "to": "nobody"}]})),
                       ("two", check({"nodes": [node("a", detail="second")]}))], "Cockpit")
        above = {n["id"]: n.get("parent") for n in found["nodes"]}
        self.assertEqual(above, {"hub": None, "a": "hub", "b": "a", "c": "hub", "x": "hub", "y": "x"})
        self.assertEqual(found["links"], [{"from": "a", "to": "b"}])
        self.assertNotIn("detail", found["nodes"][1])

    def test_slug(self):
        self.assertEqual([slug("Human Resources"), slug("Büro"), slug("??"), slug("hub")], ["human-resources", "büro", "area", "hub-area"])


if __name__ == "__main__":
    unittest.main()
