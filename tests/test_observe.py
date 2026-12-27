import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from memgov import observe
from memgov.judge import Sample
from memgov.observe import curve, end_launcher, graphics, save


class CurveTest(unittest.TestCase):
    def test_one_value_per_period(self):
        samples = [Sample(t * 1000.0, 0, 0, 1, t) for t in range(0, 26)]
        self.assertEqual(curve(samples), [0, 10, 20])


class SaveTest(unittest.TestCase):
    def test_two_reports_in_the_same_second_are_both_kept(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(observe.time, "strftime", return_value="20261226-000000"):
            paths = [save(folder, "layer", {"n": n}) for n in range(3)]
            read = []
            for path in paths:
                with open(path, encoding="utf-8") as f:
                    read.append(json.load(f)["n"])
        self.assertEqual(read, [0, 1, 2])


class GraphicsTest(unittest.TestCase):
    def test_counts_or_nothing(self):
        m = dict.fromkeys(("made", "made_bytes", "gone", "gone_bytes", "unsized", "untagged", "offered", "reclaimed", "evicted", "resident"), 0)
        got = graphics({**m, "made": 2, "made_bytes": 5 << 20, "gone": 1, "gone_bytes": 3 << 20}, 5 << 20, [(0.0, 5 << 20, 3 << 20)])
        self.assertEqual((got["made_mb"], got["destroyed_mb"], got["live_peak_mb"], got["made_destroyed_mb_at_s"]), (5, 3, 5, [[0.0, 5, 3]]))
        # con piezas sin etiqueta no se sabe si se destruyeron
        self.assertIsNone(graphics({**m, "untagged": 1}, 0, []))
        self.assertIsNone(graphics(None, None, []))


class Opened(Exception):
    pass


class LaunchTest(unittest.TestCase):
    def test_both_ways_of_opening_a_game(self):
        card = {"id": "x", "graphics_version": "1", "wine_version": "1", "launch": [sys.executable, "{exe}"], "api": ["d3d11"],
                "arch": ["x86_64"], "wrapper": "yes", "env": {"DLLS": "{root}/lib"}}
        for flag, value, opener in (("--root", "/layer", "record"), ("--launch", "open game", "record_external")):
            with self.subTest(flag), tempfile.TemporaryDirectory() as tmp:
                for name, text in (("card.json", json.dumps(card)), ("game.exe", ""), ("wrapper.dll", "")):
                    with open(os.path.join(tmp, name), "w") as f:
                        f.write(text)
                with mock.patch.object(observe, "WRAPPER", tmp + "/wrapper.dll"), \
                        mock.patch.object(observe, opener, side_effect=Opened) as opened, self.assertRaises(Opened):
                    observe.main(["--target", tmp + "/card.json", flag, value, "--out", tmp + "/out", tmp + "/game.exe"])
                if flag == "--root":
                    self.assertEqual(opened.call_args[0][1]["DLLS"], "/layer/lib")
                self.assertFalse(os.path.exists(tmp + "/dxgi.dll"), "el juego queda como estaba")


class EndLauncherTest(unittest.TestCase):
    def test_launcher_that_is_already_leaving(self):
        # macOS contesta «no permitido» si el grupo solo tiene procesos ya terminados
        game = subprocess.Popen(["sleep", "0.3"], start_new_session=True)
        with mock.patch("os.killpg", side_effect=PermissionError):
            end_launcher(game)
        self.assertEqual(game.returncode, 0)

    def test_launcher_that_stays(self):
        game = subprocess.Popen(["sleep", "30"], start_new_session=True)
        end_launcher(game)
        self.assertLess(game.returncode, 0)


if __name__ == "__main__":
    unittest.main()
