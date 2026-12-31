import contextlib
import io
import json
import os
import tempfile
import unittest

from memgov import FORMAT, compare, macos, observe
from memgov.judge import Sample


class FootprintParseTest(unittest.TestCase):
    def test_splits_graphics_own_and_other_mb(self):
        MB = 1 << 20
        raw = {
            "processes": [{
                "footprint": 3500 * MB,
                "categories": {
                    "IOAccelerator (graphics)": {"dirty": 1200 * MB, "swapped": 100 * MB},
                    "IOSurface": {"dirty": 100 * MB, "swapped": 0},
                    "Untagged": {"dirty": 1800 * MB, "swapped": 50 * MB},
                    "Malloc Small": {"dirty": 150 * MB, "swapped": 0},
                    "__DATA": {"dirty": 100 * MB, "swapped": 0},
                },
            }]
        }
        got = macos.parse_footprint(raw)
        self.assertEqual(got, {"total_mb": 3500, "graphics_mb": 1400, "own_mb": 2000, "other_mb": 100})
        self.assertIsNone(macos.parse_footprint({"processes": [{"footprint": 0, "categories": {}}]}))
        self.assertIsNone(macos.parse_footprint({}))


class RawReadingsTest(unittest.TestCase):
    def test_save_and_load_raw_readings_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            rep_path = os.path.join(tmp, "20261231-120000-mullion.json")
            frames = [100.0, 116.67, 133.33]
            samples = [Sample(100.0, 4096, 10, 1, 512, 12.5), Sample(150.0, 8192, 10, 1, 520, 45.75)]
            name = observe.save_raw(rep_path, frames, samples)
            self.assertEqual(name, "20261231-120000-mullion.raw.json.gz")
            with open(rep_path, "w", encoding="utf-8") as f:
                json.dump({"raw_readings": name}, f)
            got_frames, got_samples = observe.load_raw(rep_path)
            self.assertEqual(got_frames, frames)
            self.assertEqual(got_samples, samples)

    def test_load_raw_accepts_legacy_5_column_rows(self):
        import gzip
        with tempfile.TemporaryDirectory() as tmp:
            raw_path = os.path.join(tmp, "legacy.raw.json.gz")
            rep_path = os.path.join(tmp, "legacy.json")
            with gzip.open(raw_path, "wt", encoding="utf-8") as f:
                json.dump({"v": 1, "frames_ms": [10.0, 20.0], "samples": [[10.0, 0, 0, 1, 100]]}, f)
            with open(rep_path, "w", encoding="utf-8") as f:
                json.dump({"raw_readings": "legacy.raw.json.gz"}, f)
            got_frames, got_samples = observe.load_raw(rep_path)
            self.assertEqual(got_frames, [10.0, 20.0])
            self.assertEqual(got_samples, [Sample(10.0, 0, 0, 1, 100, 0.0)])


class CompareBuildsTest(unittest.TestCase):
    def make_report(self, layer, ver, peak_mb, own_mb=None, gfx_mb=1400):
        rep = {
            "v": FORMAT, "layer": layer, "graphics_version": ver, "wine_version": "11.23",
            "game": "Rise.exe", "end": "timeout", "timeout_s": 300, "status": "measured",
            "peak_mb": peak_mb, "stutters": [],
        }
        if own_mb is not None:
            rep["memory_breakdown"] = {"total_mb": peak_mb, "own_mb": own_mb, "graphics_mb": gfx_mb, "other_mb": 100}
        return rep

    def test_rise_case_detects_drop_via_own_mb_despite_total_noise(self):
        # Caso real de Rise: el total se solapa (5314-5403 vs 5010-5264), pero own_mb separa limpiamente (2518/2513 vs 2387/2379)
        before = [self.make_report("mullion", "before", 5314, 2518), self.make_report("mullion", "before", 5403, 2513)]
        after = [self.make_report("mullion", "after", 5010, 2387), self.make_report("mullion", "after", 5264, 2379)]
        got = compare.compare_builds(before, after)
        self.assertEqual(got["verdict"], compare.LESS)
        self.assertEqual(got["signal"], "own_mb")
        self.assertEqual(got["own_before_mb"], [2518, 2513])
        self.assertEqual(got["own_after_mb"], [2387, 2379])

    def test_detects_regression_uses_more(self):
        before = [self.make_report("mullion", "v1", 5134, 2306), self.make_report("mullion", "v1", 5085, 2298)]
        after = [self.make_report("mullion", "v2", 5314, 2518), self.make_report("mullion", "v2", 5403, 2513)]
        got = compare.compare_builds(before, after)
        self.assertEqual(got["verdict"], compare.MORE)
        self.assertGreater(got["change"], 0.05)

    def test_cli_before_after_prints_breakdown(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = os.path.join(tmp, "a.json")
            b = os.path.join(tmp, "b.json")
            with open(a, "w", encoding="utf-8") as f:
                json.dump(self.make_report("mullion", "v1", 5314, 2518), f)
            with open(b, "w", encoding="utf-8") as f:
                json.dump(self.make_report("finewine", "v2", 5010, 2387), f)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = compare.main(["--before", a, "--after", b])
            self.assertEqual(code, 0)
            self.assertIn("own memory (footprint)", out.getvalue())
            self.assertIn("2518", out.getvalue())
            self.assertIn("2387", out.getvalue())


if __name__ == "__main__":
    unittest.main()
