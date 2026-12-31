"""Tests de 0.7.1: --live en exam/observe, --under-pressure / modo stress y live_session."""
import unittest
from unittest import mock

from memgov import exam, live, observe, verdict


class Release071Test(unittest.TestCase):
    def test_stress_mode_selects_memory_reserve_probes(self):
        self.assertIn("stress", verdict.MODES)
        runs, probes, stop_early = verdict.MODES["stress"]
        self.assertEqual(runs, 1)
        self.assertFalse(stop_early)
        self.assertTrue({"record12", "indirect12", "evict12", "destroy12", "budget"} <= probes)
        selected = verdict.select_probes(list(verdict.PROBES), mode="stress")
        self.assertIn("record12", selected)
        self.assertIn("budget", selected)

    def test_memory_pressure_context_manager_bounds_and_releases(self):
        with exam.memory_pressure(False, 16384) as mb:
            self.assertEqual(mb, 0)
        # con cap_mb=64 para que el test sea rápido e inocuo
        with exam.memory_pressure(True, 16384, cap_mb=64) as mb:
            self.assertEqual(mb, 64)

    def test_follow_publishes_to_live_hub(self):
        hub = live.LiveHub()
        q = hub.subscribe()
        usage = observe.Usage()
        usage.wired_mb = 320
        samples = []
        with mock.patch.object(observe, "sample", return_value=observe.Sample(1000.0, 0, 0, 1, 512, 0.0)):
            observe.follow(samples, usage, [123], hub=hub, begun=0.0, label="game.exe")
        ev, payload = q.get_nowait()
        self.assertEqual(ev, "sample")
        self.assertEqual(payload["mb"], 512)
        self.assertEqual(payload["wired_mb"], 320)
        self.assertEqual(payload["label"], "game.exe")

    def test_live_session_disabled_yields_none(self):
        with live.live_session(False) as hub:
            self.assertIsNone(hub)


if __name__ == "__main__":
    unittest.main()
