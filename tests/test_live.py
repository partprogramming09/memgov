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
            "layer": {"id": "mullion", "graphics_version": "0.1"},
            "peak_mb": 5200,
            "duration_s": 120,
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
            "layer": {"id": "mullion", "graphics_version": "0.2"},
            "peak_mb": 5050,
            "duration_s": 120,
            "stutters": [],
            "memory_breakdown": {"total_mb": 5050, "graphics_mb": 2600, "own_mb": 2300, "other_mb": 150},
        }
        with open(os.path.join(self.root, "a.json"), "w", encoding="utf-8") as f:
            json.dump(self.rep_a, f)
        with gzip.open(os.path.join(self.root, "a.raw.json.gz"), "wt", encoding="utf-8") as f:
            json.dump({"samples": [{"at_ms": i * 250, "mb": 4000 + i * 5, "wired_mb": 2000} for i in range(10)]}, f)
        with open(os.path.join(self.root, "b.json"), "w", encoding="utf-8") as f:
            json.dump(self.rep_b, f)

    def tearDown(self):
        self.tmp.cleanup()

    def test_list_load_and_compare_helpers(self):
        items = live.list_reports(self.root)
        self.assertEqual(len(items), 2)
        self.assertEqual({it["path"] for it in items}, {"a.json", "b.json"})
        bundle = live.load_report_bundle(self.root, "a.json")
        self.assertIsNotNone(bundle)
        self.assertEqual(bundle["kind"], "observe")
        self.assertEqual(bundle["raw"]["count"], 10)
        # rechazo de path traversal
        self.assertIsNone(live.load_report_bundle(self.root, "../etc/passwd"))
        cmp_res = live.compare_pair(self.root, "a.json", "b.json")
        self.assertEqual(cmp_res["kind"], "observe")
        self.assertEqual(cmp_res["result"]["verdict"], "uses less")
        self.assertEqual(cmp_res["result"]["signal"], "own_mb")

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
                self.assertEqual(len(items), 2)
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


if __name__ == "__main__":
    unittest.main()
