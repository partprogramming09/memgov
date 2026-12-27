import json
import os
import sys
import tempfile
import unittest
from unittest import mock

from memgov import doctor
from memgov.profile import Profile


class DoctorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for name in ("exam.exe", "dxgi.dll", "system.reg"):
            open(os.path.join(self.tmp.name, name), "w").close()
        patch = mock.patch.object(doctor, "BUILD", self.tmp.name)
        patch.start()
        self.addCleanup(patch.stop)

    def card(self, launch):
        path = os.path.join(self.tmp.name, "card.json")
        with open(path, "w") as f:
            json.dump({"id": "x", "graphics_version": "1", "wine_version": "1", "launch": [launch, "{exe}"], "api": ["d3d11"], "arch": ["x86_64"], "wrapper": "no"}, f)
        return path

    def states(self, launch=sys.executable, env=None, **changes):
        healthy = {"machine": lambda: "arm64", "system": lambda: "Darwin", "pressure": lambda: 1, "free": lambda: 100 << 30}
        env = {"WINEPREFIX": self.tmp.name} if env is None else env
        return [(s, what) for s, what, _ in doctor.checks(self.card(launch), "/", env, **{**healthy, **changes}) if s != "ok"]

    def test_healthy_mac_has_nothing_to_say(self):
        self.assertEqual(self.states(), [])

    def test_names_what_is_wrong(self):
        for changes, state, word in (({"machine": lambda: "x86_64"}, "missing", "Apple Silicon"), ({"pressure": lambda: 2}, "warning", "memory"),
                                     ({"free": lambda: 0}, "warning", "disk"), ({"env": {}}, "warning", "WINEPREFIX of its own"),
                                     ({"env": {"WINEPREFIX": "/nada"}}, "warning", "already created"), ({"launch": "{root}/nada/wine"}, "missing", "opens the layer")):
            with self.subTest(word):
                (found,) = self.states(**changes)
                self.assertEqual(found[0], state)
                self.assertIn(word, found[1])

    def test_missing_program_and_bad_card(self):
        os.remove(os.path.join(self.tmp.name, "exam.exe"))
        self.assertIn(("missing", "build/exam.exe (for exam)"), self.states())
        rows = doctor.checks(os.path.join(self.tmp.name, "no.json"), "/", {}, free=lambda: 100 << 30)
        self.assertEqual(rows[-1][:2], ("missing", "card of the layer"))


    def test_trial_tells_a_layer_that_answers_from_one_that_hangs_or_lies(self):
        exam = os.path.join(self.tmp.name, "exam.exe")
        for code, seconds, want in (("print('ERR usage: exam PROBE')", 20, True), ("import time; time.sleep(60)", 1, False), ("raise SystemExit(0)", 20, False)):
            with self.subTest(code):
                layer = Profile("x", "1", "1", [sys.executable, "-c", code, "{exe}"], ["d3d11"], ["x86_64"], "no")
                self.assertEqual(doctor.trial(layer, "/", exam, seconds), want)


if __name__ == "__main__":
    unittest.main()
