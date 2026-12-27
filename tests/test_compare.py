import unittest

from memgov import FORMAT
from memgov.compare import NotComparable, compare


def report(peak, limit=None, lowered=None, **changes):
    return {"v": FORMAT, "layer": "x", "graphics_version": "1", "wine_version": "1", "game": "g.exe", "status": "measured",
            "end": "exit", "timeout_s": 60, "peak_mb": peak, "limit_mb": limit, "lowered_answers": lowered, "stutters": [], **changes}


class CompareTest(unittest.TestCase):
    def test_verdicts(self):
        base = [report(3000), report(3030)]
        cases = [
            ("uses less", base, [report(2000, 1024, 1), report(2020, 1024, 1)], "uses less"),
            ("same use", base, [report(3010, 1024, 1), report(3020, 1024, 1)], "no effect"),
            ("a drop within the usual spread", [report(3000), report(2500)], [report(2450, 1024, 1), report(2600, 1024, 1)], "no effect"),
            ("tiny drop", base, [report(2990, 1024, 1), report(2980, 1024, 1)], "no effect"),
            ("never asked, even if it used less", base, [report(2000, 1024, 0), report(2000, 1024, 0)], "did not ask"),
            ("the layer blocks the wrapper", base, [report(3000, 1024, None)] * 2, "not applied"),
        ]
        for name, a, b, expected in cases:
            with self.subTest(name):
                self.assertEqual(compare(a, b)["verdict"], expected)

    def test_one_run_is_only_a_hint(self):
        self.assertTrue(compare([report(3000)], [report(2000, 1024, 1)])["hint_only"])
        self.assertFalse(compare([report(3000)] * 2, [report(2000, 1024, 1)] * 2)["hint_only"])

    def test_refuses_what_cannot_be_compared(self):
        good = report(2000, 1024, 1)
        cases = [
            ([report(3000)], [{**good, "layer": "y"}]), ([report(3000)], [{**good, "game": "h.exe"}]),
            ([report(3000)], [{**good, "timeout_s": 30}]), ([report(3000)], [{**good, "end": "interrupted"}]),
            ([report(3000)], [{**good, "status": "error"}]), ([report(None)], [good]), ([good], [good]),
            ([report(3000)], [report(3000)]), ([report(3000)], [good, {**good, "limit_mb": 2048}]),
            ([], [good]), ([report(3000, v=1)], [{**good, "v": 1}]), ([{"v": 1}], [good]),
        ]
        for a, b in cases:
            with self.subTest(a=a, b=b), self.assertRaises(NotComparable):
                compare(a, b)


if __name__ == "__main__":
    unittest.main()
