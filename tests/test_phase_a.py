import contextlib
import io
import os
import tempfile
import threading
import time
import unittest
from unittest import mock

from memgov import clean, exam, observe, verdict as V
from tests.test_verdict import DiffTest


class ModesAndGroupsTest(unittest.TestCase):
    def test_select_probes_by_mode_group_and_dx(self):
        able = list(V.PROBES)
        det = V.select_probes(able, mode="deterministic")
        self.assertEqual(det, ["offer_texture", "offer_buffer", "samplers12", "timestamps12", "budget"])
        self.assertEqual(V.select_probes(able, mode="daily", groups=["limits"]), ["samplers12", "timestamps12", "budget"])
        self.assertEqual(V.select_probes(able, groups=["leaks"], dx="11"), ["cycles11", "shaders11"])
        self.assertEqual(V.select_probes(able, groups=["memory"], dx="12"), ["destroy12", "reload12", "evict12", "record12", "indirect12"])
        self.assertEqual(V.select_probes(able, mode="precise"), able)

    def test_stop_early_skips_extra_runs_after_disagreement(self):
        ok = {"done": {"v": 1, "probe": "budget", "step": "done", "wine": "11.0"},
              "budget": {"hr": 0, "budget_mb": 8, "other_mb": 0, "cookie": 1, "told_at_once": 0, "notice_hr": 0, "other_hr": 0}}
        calls = 0

        def fake(*_):
            nonlocal calls
            calls += 1
            return (ok, None) if calls == 1 else ({}, "boom")

        with mock.patch.object(exam, "run_once", side_effect=fake), mock.patch.object(exam, "AT_ONCE", 1):
            got = exam.exam(None, "/", "", ["budget"], 5, 64, 1, 5, threading.Event(), 16384, stop_early=True)["budget"]
        self.assertEqual(calls, 2)
        self.assertEqual(got["verdict"], V.UNKNOWN)


class AllowDiffTest(unittest.TestCase):
    def test_allow_diff_turns_minor_version_changes_into_notes(self):
        other = {**DiffTest.A, "memgov": "0.7.0", "mac": {**DiffTest.A["mac"], "macos": "27.2.1"}}
        with self.assertRaises(V.NotComparable):
            V.diff(DiffTest.A, other)
        rows, notes = V.diff(DiffTest.A, other, allow_diff=True)
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(notes), 2)
        # cambiar de arquitectura o formato sigue rechazándose siempre
        with self.assertRaises(V.NotComparable):
            V.diff(DiffTest.A, {**DiffTest.A, "arch": "i386"}, allow_diff=True)


class ExamTableDiskTest(unittest.TestCase):
    def test_table_shows_written_mb_for_shaders(self):
        rep = {"layer": "m", "arch": "x86_64", "graphics_version": "1", "wine_version": "11", "wine_reported": None, "runs": 3,
               "probes": {"shaders11": {"answers": "graphics", "verdict": "improvable", "reason": "keeps", "repeat": "r",
                                        "runs": [{"steps": {"lap3": {"written_mb": 24}}}]}}}
        self.assertIn("24 MB", exam.table(rep))


class CloseAndLockTest(unittest.TestCase):
    def test_close_checks_pids_only_once_when_already_gone(self):
        pids = mock.Mock(return_value=[])
        observe.close(pids)
        self.assertEqual(pids.call_count, 1)

    def test_measurement_lock_blocks_second_holder(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(observe, "LOCK_PATH", os.path.join(tmp, "m.lock")), \
                mock.patch.dict(os.environ, {"MEMGOV_NO_LOCK": ""}):
            with observe.measurement_lock():
                with self.assertRaises(OSError):
                    with observe.measurement_lock():
                        pass


class CleanTest(unittest.TestCase):
    def test_finds_and_removes_only_safe_targets(self):
        with tempfile.TemporaryDirectory() as caches, tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as results:
            cdir = os.path.join(caches, "layer", "memgov_tmp123.exe")
            os.makedirs(cdir)
            with open(os.path.join(cdir, "a"), "wb") as f:
                f.write(b"x" * 1024)
            stale = os.path.join(tmp, "memgov-prefix-old")
            fresh = os.path.join(tmp, "memgov-prefix-new")
            os.makedirs(stale)
            os.makedirs(fresh)
            old_t = time.time() - 7200
            os.utime(stale, (old_t, old_t))
            disc = os.path.join(results, "0-descartada", "shots")
            good = os.path.join(results, "1", "shots")
            os.makedirs(disc)
            os.makedirs(good)
            png_bad = os.path.join(disc, "000.png")
            json_bad = os.path.join(results, "0-descartada", "rep.json")
            png_good = os.path.join(good, "000.png")
            for p in (png_bad, json_bad, png_good):
                with open(p, "wb") as f:
                    f.write(b"1234")
            found = clean.find_targets(results, screenshots=True, caches=caches, tmp_dir=tmp)
            paths = {p for _, p, _ in found}
            self.assertEqual(paths, {cdir, stale, png_bad})
            self.assertNotIn(fresh, paths)
            self.assertNotIn(json_bad, paths)
            self.assertNotIn(png_good, paths)
            clean.remove_targets(found)
            self.assertFalse(os.path.exists(cdir))
            self.assertFalse(os.path.exists(stale))
            self.assertFalse(os.path.exists(png_bad))
            self.assertTrue(os.path.exists(json_bad))
            self.assertTrue(os.path.exists(png_good))

    def test_dry_run_does_not_delete(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out:
            with mock.patch.object(clean, "find_targets", return_value=[(clean.t("cache"), tmp, 1024)]):
                self.assertEqual(clean.main([]), 0)
            self.assertTrue(os.path.exists(tmp))
            self.assertIn("--yes", out.getvalue())


if __name__ == "__main__":
    unittest.main()
