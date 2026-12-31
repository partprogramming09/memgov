"""Tests de 0.7.1: --live en exam/observe, --under-pressure / modo stress y live_session."""
import json
import os
import tempfile
import threading
import unittest
import urllib.request
from unittest import mock

from memgov import FORMAT, exam, live, observe, verdict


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

    def test_live_session_finish_delivers_sample_and_bundle(self):
        import contextlib
        import io
        import time
        with tempfile.TemporaryDirectory() as tmp:
            rep = {
                "v": FORMAT, "status": "measured", "end": "timeout", "timeout_s": 10,
                "game": "g.exe", "layer": "mullion", "graphics_version": "0.1",
                "wine_version": "11.0", "peak_mb": 500, "stutters": [],
            }
            with open(os.path.join(tmp, "a.json"), "w", encoding="utf-8") as f:
                json.dump(rep, f)
            captured = []
            ready = threading.Event()
            seen = threading.Event()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                with live.live_session(True, tmp, port=0) as hub:
                    line = buf.getvalue().strip()
                    url = next(tok for tok in line.split() if tok.startswith("http://"))

                    def reader():
                        ready.set()
                        with urllib.request.urlopen(url + "api/events", timeout=3) as r:
                            captured.append(r.read().decode("utf-8"))
                        seen.set()

                    t = threading.Thread(target=reader, daemon=True)
                    t.start()
                    ready.wait(timeout=2)
                    time.sleep(0.1)
                    hub.publish("sample", {"at_s": 1.0, "mb": 500, "wired_mb": 200, "label": "g.exe"})
                    hub.finish(tmp, "a.json")
                    self.assertTrue(seen.wait(timeout=3))
                    t.join(timeout=2)
            body = captured[0]
            self.assertIn("event: sample", body)
            self.assertIn("event: done", body)
            done_line = body.split("event: done", 1)[1].splitlines()[1]
            payload = json.loads(done_line[6:])
            self.assertEqual(payload["path"], "a.json")
            self.assertEqual(payload["bundle"]["kind"], "observe")
            self.assertEqual(len(payload["reports"]), 1)

    def test_live_session_fallback_done_without_finish(self):
        import contextlib
        import io
        import time
        buf = io.StringIO()
        captured = []
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(buf):
            with live.live_session(True, tmp, port=0):
                url = next(tok for tok in buf.getvalue().split() if tok.startswith("http://"))
                t = threading.Thread(target=lambda: captured.append(
                    urllib.request.urlopen(url + "api/events", timeout=3).read().decode("utf-8")), daemon=True)
                t.start()
                time.sleep(0.1)
            t.join(timeout=2)
        self.assertTrue(captured)
        self.assertIn("event: done", captured[0])
        self.assertIn("data: {}", captured[0])

    def test_under_pressure_records_peak_and_warns_when_normal(self):
        import contextlib
        import io
        import sys
        done = {"budget": {"answers": "graphics", "runs": [{"steps": {"done": {"wine": "11.0"}}}], "verdict": "passes", "reason": "ok"}}
        mac = {"macos": "27.2", "chip": "M1 Pro", "ram_mb": 16384, "battery": False, "swap_used_mb": 0, "pressure": 1}
        for levels, want_peak, expect_warn in (([1, 1, 1], 1, True), ([1, 2, 1], 2, False)):
            seq = iter(levels)
            def fake_pressure():
                try:
                    return next(seq)
                except StopIteration:
                    return levels[-1]
            with self.subTest(levels=levels), tempfile.TemporaryDirectory() as tmp:
                card = os.path.join(tmp, "card.json")
                out = os.path.join(tmp, "out")
                with open(card, "w", encoding="utf-8") as f:
                    json.dump({"id": "x", "graphics_version": "1", "wine_version": "2", "launch": [sys.executable, "{exe}"],
                               "api": ["d3d11"], "arch": ["x86_64"], "wrapper": "no"}, f)
                printed = io.StringIO()
                with mock.patch.object(exam.macos, "machine", return_value=dict(mac)), \
                     mock.patch.object(exam.macos, "pressure", side_effect=fake_pressure), \
                     mock.patch.object(exam, "exam", return_value=done), \
                     mock.patch.object(exam, "EXAM", __file__), \
                     mock.patch.object(exam, "memory_pressure", lambda enabled, ram_mb: contextlib.nullcontext(2048 if enabled else 0)), \
                     mock.patch("signal.signal"), \
                     contextlib.redirect_stdout(printed):
                    code = exam.main(["--target", card, "--root", tmp, "--probe", "budget", "--under-pressure", "--runs", "1", "--out", out])
                self.assertEqual(code, 0)
                rep_file = os.path.join(out, os.listdir(out)[0])
                with open(rep_file, encoding="utf-8") as f:
                    rep = json.load(f)
                self.assertTrue(rep["under_pressure"])
                self.assertEqual(rep["pressure_mb"], 2048)
                self.assertEqual(rep["pressure_before"], 1)
                self.assertEqual(rep["pressure_peak"], want_peak)
                text = printed.getvalue()
                if expect_warn:
                    self.assertIn("warning: --under-pressure held 2048 MB", text)
                    self.assertIn("1 → 1", text)
                else:
                    self.assertNotIn("stayed normal", text)
                    self.assertIn("under pressure: held 2048 MB", text)
                    self.assertIn("1 → 2", text)


if __name__ == "__main__":
    unittest.main()
