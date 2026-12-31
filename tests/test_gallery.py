import importlib.util
import os
import unittest

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "probes", "gallery.py")
spec = importlib.util.spec_from_file_location("gallery", PATH)
gallery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gallery)


def drawn(levels, readings):
    lines = []
    bars = gallery.Bars(levels, lines.append)
    for mb, steps in readings:
        bars(mb, steps)
    return bars, lines


class BarsTest(unittest.TestCase):
    def test_a_level_is_counted_from_the_start_and_the_scale_doubles(self):
        empty = {"empty": {"mb": [40, 50]}}
        _, lines = drawn(True, [(45, {}), (45, {"empty": {}}), (49, empty), (306, empty), (600, empty)])
        self.assertEqual(lines, ["top 512", "0 0 256", "1 256 256", "top 1024", "2 550 256"])

    def test_each_lap_is_compared_with_the_first(self):
        start = {"start": {"mb": [40]}}
        one = {**start, "lap1": {"mb": [48, 50]}}
        two = {**one, "lap2": {"mb": [60]}}
        # con una vuelta anunciada y sin medir, todavía cuenta la anterior
        bars, lines = drawn(False, [(39, {}), (47, start), (49, {**start, "lap1": {"mb": [None]}}), (58, one), (70, two)])
        self.assertEqual(lines, ["top 64", "0 47 47", "0 49 49", "1 58 50", "top 128", "2 70 50"])
        lines.clear()
        done = {**two, "lap3": {"mb": [69]}}
        bars(71, done)
        self.assertEqual(lines, [])
        bars.settle(done)
        self.assertEqual(lines, ["0 50 50", "1 60 50", "2 69 50"])

    def test_lists_are_drawn_along_time_and_kept_memory_stands_out(self):
        empty = {"empty": {"mb": [50]}}
        filled = {**empty, "filled": {"mb": [250]}}
        gone = {**filled, "released": {"hr": 0}}
        for probe, held in (("record12", 200), ("indirect12", 64)):
            with self.subTest(probe):
                lines, now = [], [100.0]
                bars = gallery.TimeBars(probe, lines.append, lambda: now[0])
                for at, mb, steps in ((90, 40, {}), (100, 50, empty), (100.1, 60, empty), (100.3, 250, filled), (101, 240, gone), (399, 60, gone),
                                      # ya medido: lo que baje después es el programa cerrándose
                                      (399.5, 0, {**gone, "released": {"hr": 0, "mb": [60]}}), (9999, 60, gone)):
                    now[0] = at
                    bars(mb, steps)
                # la misma barra dos veces: vale la última; los huecos entre lecturas repiten la anterior
                self.assertEqual(lines[:7], ["top 512", "0 0 0", "0 10 10", f"1 200 {held}", "2 200 20", "3 200 20", "4 190 20"])
                self.assertEqual(lines[-1], f"{gallery.MOST_BARS - 1} 10 20")
                self.assertEqual(len(lines), 2 + gallery.MOST_BARS)


if __name__ == "__main__":
    unittest.main()
