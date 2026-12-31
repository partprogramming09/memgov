"""Tests del panel web local `memgov live` (HTTP + SSE + API de informes y comparación A vs B)."""
import gzip
import json
import os
import tempfile
import threading
import unittest
import urllib.request

from memgov import FORMAT, live


class LiveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.rep_a = {
            "v": FORMAT,
            "status": "measured",
            "end": "timeout",
            "timeout_s": 120,
            "game": "rise.exe",
            "layer": "mullion",
            "graphics_version": "0.1",
            "wine_version": "11.0",
            "peak_mb": 5200,
            "stutters": [{"at_s": 15.2, "ms": 84, "swap": "apart"}],
            "memory_breakdown": {"total_mb": 5200, "graphics_mb": 2600, "own_mb": 2515, "other_mb": 85},
            "raw_readings": "a.raw.json.gz",
        }
        self.rep_b = {
            "v": FORMAT,
            "status": "measured",
            "end": "timeout",
            "timeout_s": 120,
            "game": "rise.exe",
            "layer": "mullion",
            "graphics_version": "0.2",
            "wine_version": "11.0",
            "peak_mb": 5050,
            "stutters": [],
            "memory_breakdown": {"total_mb": 5050, "graphics_mb": 2600, "own_mb": 2300, "other_mb": 150},
        }
        with open(os.path.join(self.root, "a.json"), "w", encoding="utf-8") as f:
            json.dump(self.rep_a, f)
        with gzip.open(os.path.join(self.root, "a.raw.json.gz"), "wt", encoding="utf-8") as f:
            json.dump({"v": 1, "frames_ms": [10.0, 20.0],
                       "samples": [[i * 250, 0, 0, 1, 4000 + i * 5] for i in range(10)]}, f)
        with open(os.path.join(self.root, "b.json"), "w", encoding="utf-8") as f:
            json.dump(self.rep_b, f)
        self.exam = {
            "v": FORMAT, "memgov": "0.7.1", "arch": "x86_64",
            "mac": {"macos": "27.2", "chip": "M1 Pro", "ram_mb": 16384, "battery": False},
            "layer": "mullion", "graphics_version": "0.1", "wine_version": "11.0", "wine_reported": "11.0",
            "size_mb": 256, "runs": 1, "interrupted": False,
            "probes": {"destroy12": {"verdict": "passes", "reason": "ok"},
                       "record12": {"verdict": "improvable", "reason": "it keeps the memory"}},
        }
        with open(os.path.join(self.root, "exam.json"), "w", encoding="utf-8") as f:
            json.dump(self.exam, f)
        self.demo = {
            "demo": "draw-views",
            "gpu": "Apple M1 Pro",
            "budget_mb": 8486,
            "summary": "0.0 -> 0.3 MS",
            "metrics": {"step_500": 0.033},
        }
        with open(os.path.join(self.root, "demo.json"), "w", encoding="utf-8") as f:
            json.dump(self.demo, f)
        self.rep_no_split = {
            "v": FORMAT,
            "status": "measured",
            "end": "exit",
            "timeout_s": 60,
            "game": "known_frames.exe",
            "layer": "mullion",
            "graphics_version": "0.1",
            "wine_version": "11.0",
            "peak_mb": 420,
            "wired_peak_mb": 320,
            "stutters": [],
            "memory_breakdown": None,
        }
        with open(os.path.join(self.root, "c.json"), "w", encoding="utf-8") as f:
            json.dump(self.rep_no_split, f)

    def tearDown(self):
        self.tmp.cleanup()

    def test_list_load_and_compare_helpers(self):
        items = live.list_reports(self.root)
        self.assertEqual(len(items), 5)
        self.assertEqual({it["path"] for it in items}, {"a.json", "b.json", "c.json", "exam.json", "demo.json"})
        by_path = {it["path"]: it for it in items}
        self.assertEqual(by_path["exam.json"]["kind"], "exam")
        self.assertEqual(by_path["exam.json"]["layer"], "mullion")
        self.assertEqual(by_path["exam.json"]["summary"]["passes"], 1)
        self.assertEqual(by_path["exam.json"]["summary"]["improvable"], 1)
        self.assertEqual(by_path["demo.json"]["kind"], "demo")
        self.assertEqual(by_path["demo.json"]["summary"], {"step_500": 0.033})
        self.assertEqual(by_path["c.json"]["kind"], "observe")
        self.assertIsNone(by_path["c.json"]["summary"]["own_mb"])
        bundle = live.load_report_bundle(self.root, "a.json")
        self.assertIsNotNone(bundle)
        self.assertEqual(bundle["kind"], "observe")
        self.assertEqual(bundle["raw"]["count"], 10)
        self.assertEqual(bundle["raw"]["duration_s"], 2.25)
        self.assertEqual(bundle["raw"]["samples"][0], {"t_s": 0.0, "mb": 4000, "wired_mb": 0})
        demo_bundle = live.load_report_bundle(self.root, "demo.json")
        self.assertIsNotNone(demo_bundle)
        self.assertEqual(demo_bundle["kind"], "demo")
        c_bundle = live.load_report_bundle(self.root, "c.json")
        self.assertIsNotNone(c_bundle)
        self.assertEqual(c_bundle["kind"], "observe")
        self.assertEqual(c_bundle["report"]["wired_peak_mb"], 320)
        # rechazo de path traversal
        self.assertIsNone(live.load_report_bundle(self.root, "../etc/passwd"))
        cmp_res = live.compare_pair(self.root, "a.json", "b.json")
        self.assertEqual(cmp_res["kind"], "observe")
        self.assertEqual(cmp_res["result"]["verdict"], "uses less")
        self.assertEqual(cmp_res["result"]["signal"], "own_mb")
        exam_bundle = live.load_report_bundle(self.root, "exam.json")
        self.assertEqual(exam_bundle["kind"], "exam")
        exam_cmp = live.compare_pair(self.root, "exam.json", "exam.json")
        self.assertEqual(exam_cmp["kind"], "exam")
        self.assertEqual(exam_cmp["exit_code"], 0)

    def test_http_endpoints_and_sse_hub(self):
        hub = live.LiveHub()
        hub.publish("sample", {"at_s": 1.0, "mb": 512, "wired_mb": 256, "label": "test"})
        server, _ = live.start_server(self.root, host="127.0.0.1", port=0, hub=hub)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/") as r:
                html = r.read().decode("utf-8")
                self.assertIn("memgov live", html)
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/reports") as r:
                items = json.loads(r.read().decode("utf-8"))
                self.assertEqual(len(items), 5)
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/report?path=exam.json") as r:
                exam_bundle = json.loads(r.read().decode("utf-8"))
                self.assertEqual(exam_bundle["kind"], "exam")
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/compare?a=a.json&b=b.json") as r:
                cmp_res = json.loads(r.read().decode("utf-8"))
                self.assertEqual(cmp_res["result"]["verdict"], "uses less")
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/events", timeout=3) as r:
                first = r.readline().decode("utf-8")
                self.assertIn("connected", first)
                lines = []
                for _ in range(4):
                    lines.append(r.readline().decode("utf-8"))
                joined = "".join(lines)
                self.assertIn("event: sample", joined)
                self.assertIn("512", joined)
        finally:
            server.shutdown()
            server.server_close()

    def test_finish_event_delivers_bundle_and_closes_sse_stream(self):
        hub = live.LiveHub()
        server, _ = live.start_server(self.root, host="127.0.0.1", port=0, hub=hub)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            def finish_soon():
                import time
                time.sleep(0.1)
                hub.finish(self.root, "a.json")

            finisher = threading.Thread(target=finish_soon, daemon=True)
            finisher.start()
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/events", timeout=3) as r:
                body = r.read().decode("utf-8")
            finisher.join(timeout=2)
            self.assertIn("event: done", body)
            data_line = next(line[6:] for line in body.splitlines() if line.startswith("data: "))
            payload = json.loads(data_line)
            self.assertEqual(payload["path"], "a.json")
            self.assertEqual(payload["bundle"]["kind"], "observe")
            self.assertEqual(payload["bundle"]["raw"]["count"], 10)
            self.assertEqual(len(payload["reports"]), 5)
            self.assertTrue(hub.wait_drained(timeout=1.0))
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
