"""Tests de la Fase D: clasificación de tirones sin swap, re-evaluación de crudos, sidescreen --name y MCP ampliado."""
import json
import os
import tempfile
import unittest
from unittest import mock

from memgov import FORMAT, auto, judge, mcp


class PhaseDTest(unittest.TestCase):
    def _frames_with_stutter(self, stutter_ms=120.0):
        # 70 frames a 10 ms, luego 1 tirón, luego 10 frames a 10 ms
        frames = [i * 10.0 for i in range(70)]
        frames.append(frames[-1] + stutter_ms)
        for _ in range(10):
            frames.append(frames[-1] + 10.0)
        return frames

    def test_non_swap_stutter_causes_disk_cpu_waiting(self):
        frames = self._frames_with_stutter(120.0)
        # 1) Disk read without swap -> cause = "disk"
        samples_disk = [judge.Sample(t * 50.0, 0 if t < 15 else 500_000, 0, 1, 200, 0.0) for t in range(30)]
        v_disk = judge.judge(frames, samples_disk)
        self.assertEqual(len(v_disk.stutters), 1)
        self.assertEqual(v_disk.stutters[0].label, judge.APART)
        self.assertEqual(v_disk.stutters[0].cause, judge.CAUSE_DISK)

        # 2) CPU busy without disk/swap -> cause = "cpu"
        samples_cpu = [judge.Sample(t * 50.0, 0, 0, 1, 200, 0.0 if t < 15 else 150.0) for t in range(30)]
        v_cpu = judge.judge(frames, samples_cpu)
        self.assertEqual(v_cpu.stutters[0].label, judge.APART)
        self.assertEqual(v_cpu.stutters[0].cause, judge.CAUSE_CPU)

        # 3) Neither disk nor CPU nor swap -> cause = "waiting"
        samples_wait = [judge.Sample(t * 50.0, 0, 0, 1, 200, 0.0) for t in range(30)]
        v_wait = judge.judge(frames, samples_wait)
        self.assertEqual(v_wait.stutters[0].label, judge.APART)
        self.assertEqual(v_wait.stutters[0].cause, judge.CAUSE_WAITING)

        # rejudge helper returns dicts with cause
        rejudged = judge.rejudge(frames, samples_cpu)
        self.assertEqual(len(rejudged), 1)
        self.assertEqual(rejudged[0]["cause"], judge.CAUSE_CPU)

        # round-trip via save_raw / load_raw must preserve cpu_ms so rejudge still sees CAUSE_CPU
        from memgov import observe
        with tempfile.TemporaryDirectory() as tmp:
            rep_path = os.path.join(tmp, "cpu.json")
            raw_name = observe.save_raw(rep_path, frames, samples_cpu)
            with open(rep_path, "w", encoding="utf-8") as f:
                json.dump({"raw_readings": raw_name}, f)
            got_frames, got_samples = observe.load_raw(rep_path)
        self.assertEqual(judge.rejudge(got_frames, got_samples)[0]["cause"], judge.CAUSE_CPU)

    def test_auto_attach_prefers_name_and_falls_back_to_pid(self):
        calls = []

        def fake_screen(*args, **kwargs):
            calls.append(args)
            if args[:2] == ("attach", "--name"):
                raise auto.ToolError("unknown option --name")
            return {"different": True}

        obs = mock.Mock()
        obs.pid = 999
        obs.poll.side_effect = [None, None, 0]  # abierto al buscar PID, abierto al empezar, luego cierra

        with mock.patch.object(auto, "screen", side_effect=fake_screen), \
             mock.patch.object(auto.macos, "pids_running", return_value=[12345]), \
             mock.patch.object(auto.time, "sleep"), \
             mock.patch.object(auto.subprocess, "run"):
            with tempfile.TemporaryDirectory() as tmp:
                auto.play(obs, "/games/rise.exe", (None, (10, 10), [], []), tmp, "test")
        self.assertEqual(calls[0][:3], ("attach", "--name", "rise.exe"))
        self.assertEqual(calls[1][:2], ("attach", 12345))

    def test_mcp_exam_options_and_exam_compare(self):
        self.assertIn("mode", mcp.TOOLS["exam"][1])
        self.assertIn("group", mcp.TOOLS["exam"][1])
        self.assertIn("size_mb", mcp.TOOLS["exam"][1])
        self.assertIn("seed", mcp.TOOLS["exam"][1])
        self.assertIn("timeout", mcp.TOOLS["exam"][1])
        self.assertIn("exam_compare", mcp.TOOLS)

        base = {
            "v": FORMAT, "memgov": "0.6.0", "arch": "x86_64",
            "mac": {"macos": "27.2", "chip": "M1 Pro", "ram_mb": 16384, "battery": False},
            "layer": "mullion", "graphics_version": "0.1", "wine_version": "10.0", "wine_reported": "10.0",
            "size_mb": 256, "runs": 3, "interrupted": False,
            "probes": {"destroy12": {"verdict": "passes", "reason": "ok"}},
        }
        curr = {
            **base, "memgov": "0.7.0",
            "probes": {"destroy12": {"verdict": "breaks", "reason": "kept"}},
        }
        with tempfile.TemporaryDirectory() as tmp:
            p1, p2 = os.path.join(tmp, "b.json"), os.path.join(tmp, "c.json")
            with open(p1, "w", encoding="utf-8") as f:
                json.dump(base, f)
            with open(p2, "w", encoding="utf-8") as f:
                json.dump(curr, f)
            srv = mcp.Server(lambda m: None)
            res = srv.exam_compare({"baseline": p1, "current": p2, "allow_diff": True})
            self.assertEqual(res["state"], "finished")
            self.assertEqual(res["exit_code"], 1)
            self.assertTrue(any(c["probe"] == "destroy12" for c in res["changes"]))


if __name__ == "__main__":
    unittest.main()
