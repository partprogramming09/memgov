import contextlib
import io
import json
import os
import tempfile
import unittest

from memgov import FORMAT
from memgov.release import NotAnswered, main, released


def report(rows, **changes):
    g = {"made_destroyed_mb_at_s": rows, "unknown_size": 0, "offered": 0, "evicted": 0}
    g.update({k: v for k, v in changes.items() if k in g})
    return {"v": changes.get("v", FORMAT), "status": changes.get("status", "measured"), "game": "x.exe", "layer": "x", "peak_mb": 900,
            "graphics": changes.get("graphics", g)}


class ReleaseTest(unittest.TestCase):
    def test_verdicts(self):
        for name, rows, verdict, destroyed in (
                # 128 MB soltados al cargar no son memoria soltada jugando
                ("load only", [[0.0, 100, 0], [10.0, 640, 128], [20.0, 640, 128], [40.0, 640, 128]], "barely releases", 0),
                ("below", [[20.0, 1000, 0], [40.0, 1099, 99]], "barely releases", 99),
                ("limit", [[20.0, 1000, 0], [40.0, 1100, 100]], "releases", 100),
                ("replaces it all", [[20.0, 640, 128], [40.0, 1664, 1152]], "releases", 1024)):
            with self.subTest(name):
                got = released(report(rows), 20)
                self.assertEqual((got["verdict"], got["destroyed_mb"]), (verdict, destroyed))

    def test_never_guesses(self):
        good = [[0.0, 10, 0], [20.0, 100, 0], [40.0, 100, 0]]
        for name, r, start in (
                ("not counted", report(good, graphics=None), 20),
                ("unknown sizes", report(good, unknown_size=1), 20),
                ("not measured", report(good, status="inconclusive"), 20),
                ("game over before", report(good), 41),
                ("one reading", report(good), 40),
                ("nothing alive", report([[20.0, 0, 0], [40.0, 0, 0]]), 20),
                ("goes back", report([[20.0, 100, 50], [40.0, 100, 40]]), 20),
                ("wrong type", report([[20.0, "100", 0], [40.0, 100, 0]]), 20),
                ("missing field", {"v": FORMAT, "status": "measured"}, 20),
                ("another version", report(good, v=1), 20),
                ("not a report", [], 20)):
            with self.subTest(name), self.assertRaises(NotAnswered):
                released(r, start)

    def test_what_the_person_reads(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as said:
            path = os.path.join(tmp, "r.json")
            with open(path, "w") as f:
                json.dump(report([[20.0, 1000, 0], [40.0, 1250, 250]], evicted=1), f)
            self.assertEqual(main(["--from-s", "20", path]), 0)
        self.assertIn("releases: in 20.0 s it destroyed 250 MB; it held 1000 MB at once (25 %); at some point it lent", said.getvalue())

    def test_exit_code_of_an_unreadable_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "r.json")
            with open(path, "w") as f:
                json.dump(report([]), f)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["--from-s", "20", path]), 3)


if __name__ == "__main__":
    unittest.main()
