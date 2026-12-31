import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from memgov import exam, macos
from memgov.profile import Profile, read

HERE = os.path.dirname(os.path.abspath(__file__))
# para no contar los procesos de otra suite que corra a la vez
MARK = f"memgov-suite-{os.getpid()}"


# un Mac de mentira para lo que solo copia sus datos al informe: así corre en cualquier sistema
MAC = {"macos": "1", "chip": "x", "ram_mb": 16384, "battery": False, "swap_used_mb": 0, "pressure": 1}


def by_name(name, _):
    rows = subprocess.run(["pgrep", "-f", name], capture_output=True, text=True).stdout.split()
    return [int(p) for p in rows]


def run(mode, timeout=20, stop=None):
    layer = Profile("fake", "1", "1", [sys.executable, os.path.join(HERE, "fake_layer.py"), MARK, "{exe}"], ["d3d11"], ["x86_64"], "no", {"FAKE_MODE": mode})
    with tempfile.NamedTemporaryFile() as empty:
        steps, why = exam.run_once(layer, "/", empty.name, "offer_texture", 64, 1, timeout, stop or threading.Event(), (0, 0.2))
    return ("inconclusive", why) if why else exam.judge("offer_texture", 64, steps, 16384)


@unittest.skipUnless(sys.platform == "darwin", "mide memoria de verdad")
@mock.patch.object(exam, "READ_EVERY_S", 0.05)
@mock.patch.object(macos, "pids_running", by_name)
class FakeLayerTest(unittest.TestCase):
    def test_catches_planted_faults_and_spares_healthy_layers(self):
        cases = [("frees", 20, "passes", "gave the memory back"), ("keeps", 20, "improvable", "gives nothing back"), ("orphan", 20, "passes", "gave the memory back"), ("lies", 20, "breaks", "changed"),
                 ("silent", 20, "breaks", "does not say"), ("crash", 20, "inconclusive", "closed by itself"), ("garbage", 20, "inconclusive", "invalid message"),
                 ("hang", 3, "inconclusive", "cut off"),
                 # una capa lenta que sigue avanzando no está atascada
                 ("slow", 1.5, "passes", "gave the memory back"),
                 # medir no gasta el plazo de la capa
                 ("frees", 2, "passes", "gave the memory back")]
        with ThreadPoolExecutor(3) as pool:
            for (mode, _, verdict, why), got in zip(cases, pool.map(lambda c: run(c[0], c[1]), cases)):
                with self.subTest(mode):
                    self.assertEqual(got[0], verdict, got[1])
                    self.assertIn(why, got[1])
        self.assertEqual(by_name(MARK, None), [])

    def test_opens_one_program_at_a_time(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.NamedTemporaryFile() as empty:
            layer = Profile("fake", "1", "1", [sys.executable, os.path.join(HERE, "fake_layer.py"), MARK, "{exe}"], ["d3d11"], ["x86_64"], "no",
                            {"FAKE_MODE": "alone", "FAKE_OPENING": os.path.join(tmp, "opening")})
            with mock.patch.object(exam, "READ_AT_S", (0, 0.2)):
                got = exam.exam(layer, "/", empty.name, ["offer_texture", "offer_buffer"], 3, 64, 1, 20, threading.Event(), 16384)
        self.assertEqual({p: (r["verdict"], r["reason"]) for p, r in got.items()},
                         {p: ("passes", "it gave the memory back") for p in ("offer_texture", "offer_buffer")})

    def test_a_program_stuck_while_opening_does_not_stop_the_rest(self):
        with mock.patch.object(exam, "OPENING_MAX_S", 0.2), ThreadPoolExecutor(3) as pool:
            begun = time.monotonic()
            got = list(pool.map(lambda _: run("stuck", 2), range(3)))
        self.assertEqual({v for v, _ in got}, {"inconclusive"})
        self.assertLess(time.monotonic() - begun, 5, "se esperaron unas a otras el plazo entero")

    def test_a_card_that_cannot_run_does_not_block_the_next(self):
        layer = Profile("fake", "1", "1", [sys.executable, "{exe}"], ["d3d11"], ["x86_64"], "no", {"FAKE_MODE": "with\0null"})
        with tempfile.NamedTemporaryFile() as empty, self.assertRaises(ValueError):
            exam.run_once(layer, "/", empty.name, "offer_texture", 64, 1, 5, threading.Event())
        free = exam.OPENING.acquire(timeout=0)
        if free:
            exam.OPENING.release()
        self.assertTrue(free)

    def test_interrupted_run_closes_what_it_opened(self):
        stop = threading.Event()
        seen = []
        threading.Timer(0.7, lambda: (seen.extend(by_name(MARK, None)), stop.set())).start()
        self.assertEqual(run("hang", 20, stop), ("inconclusive", "it was interrupted"))
        self.assertTrue(seen, "la marca no encuentra la capa falsa: la comprobación siguiente no valdría")
        self.assertEqual(by_name(MARK, None), [])


class SteadyTest(unittest.TestCase):
    def test_waits_for_late_leftovers(self):
        for sizes, last in (([349] * 3 + [285] * 20, 285), ([10] * 20, 10), ([5, None], None)):
            with self.subTest(sizes):
                left = iter(sizes)
                seen, quiet = exam.steady(lambda: next(left), lambda s: False)
                self.assertEqual((seen[-1], quiet), (last, True))

    def test_says_when_it_never_settles(self):
        sizes = iter(range(0, 10 ** 9, 10))
        with mock.patch.object(exam, "STEADY_MAX_S", 0.05):
            self.assertFalse(exam.steady(lambda: next(sizes), lambda s: False)[1])


class FollowTest(unittest.TestCase):
    def test_enough_given_back(self):
        # en las listas el tamaño lo pone la capa: 10 % de lo que subió, no de los MB pedidos
        for probe, empty, filled, want in (("destroy12", 40, None, 65.6), ("record12", 40, 240, 60), ("indirect12", 40, 30, 40),
                                           ("record12", 40, None, None), ("destroy11", None, 300, None)):
            with self.subTest(probe=probe, empty=empty, filled=filled):
                got = exam.enough(probe, 256, {"empty": {"mb": [1, empty]}, "filled": {"mb": [filled]}})
                self.assertEqual(got if got is None else round(got, 1), want)
        self.assertIsNone(exam.enough("record12", 256, {}))

    def test_how_long_it_keeps_reading(self):
        slow = [800] + [800 - 32 * (n // 2) for n in range(60)]
        for name, sizes, enough, last, seconds in (("poco a poco", slow, 60, 32, 240), ("se queda", [300] * 60, 60, 300, 30),
                                                   ("de golpe", [300, 20], 60, 20, 1), ("sin seguir", [300] * 60, None, 300, 5), ("se cerró", [300, None, None], 60, None, 5)):
            with self.subTest(name), mock.patch.object(exam, "SLOW_MAX_S", 1000):
                left = iter(sizes)
                seen, at = exam.follow(lambda: next(left), lambda s: False, (0, 1) if name == "de golpe" else (0, 1, 5), enough)
                self.assertEqual((seen[-1], at[-1]), (last, seconds))


class ForgetTest(unittest.TestCase):
    def test_it_erases_only_what_was_kept_for_that_program(self):
        with tempfile.TemporaryDirectory() as caches:
            for folder in ("one/memgov_a.exe", "two/memgov_a.exe", "one/memgov_b.exe", "one/game.exe"):
                os.makedirs(os.path.join(caches, folder, "inside"))
            exam.forget("memgov_a.exe", caches)
            self.assertEqual(sorted(os.listdir(os.path.join(caches, "one"))), ["game.exe", "memgov_b.exe"])
            self.assertEqual(os.listdir(os.path.join(caches, "two")), [])


class ProbesTest(unittest.TestCase):
    def test_only_what_the_layer_offers(self):
        self.assertEqual(exam.offered(["d3d11"]), ["mem_reset", "offer_texture", "offer_buffer", "destroy11", "reload11", "cycles11", "shaders11", "budget"])
        self.assertEqual(exam.offered(["d3d11", "d3d12"]), list(exam.PROBES))


@mock.patch.object(macos, "machine", lambda: dict(MAC))
class ReportTest(unittest.TestCase):
    def test_report_has_no_user_or_folders(self):
        done = {p: {"answers": "graphics", "runs": [], "verdict": "improvable", "reason": "x"} for p in exam.PROBES}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(exam, "exam", return_value=done), \
                mock.patch.object(exam, "EXAM", __file__), mock.patch("builtins.print"), mock.patch("signal.signal"):
            card = os.path.join(tmp, "card.json")
            with open(card, "w") as f:
                json.dump({"id": "x", "graphics_version": "1", "wine_version": "2", "launch": [sys.executable, "{exe}"],
                           "api": ["d3d11", "d3d12"], "arch": ["x86_64"], "wrapper": "yes"}, f)
            self.assertEqual(exam.main(["--target", card, "--root", tmp, "--out", tmp + "/out"]), 0)
            with open(os.path.join(tmp, "out", os.listdir(tmp + "/out")[0])) as f:
                text = f.read()
        for private in (tmp, os.path.expanduser("~"), os.uname().nodename):
            self.assertNotIn(private, text)
        self.assertIn("--target <card> --root <installation> --probe evict12", text)
        self.assertIn("--timeout 60", text)


@mock.patch.object(macos, "machine", lambda: dict(MAC))
class BaselineTest(unittest.TestCase):
    def run_main(self, tmp, verdict, *extra, wine="11.0"):
        done = {"budget": {"answers": "graphics", "runs": [{"steps": {"done": {"wine": wine}}}], "verdict": verdict, "reason": "x"}}
        card = os.path.join(tmp, "card.json")
        with open(card, "w") as f:
            json.dump({"id": "x", "graphics_version": "1", "wine_version": "2", "launch": [sys.executable, "{exe}"],
                       "api": ["d3d11"], "arch": ["x86_64"], "wrapper": "no"}, f)
        out = tempfile.mkdtemp(dir=tmp)
        with mock.patch.object(exam, "exam", return_value=done) as measured, mock.patch.object(exam, "EXAM", __file__), \
                mock.patch("builtins.print"), mock.patch("signal.signal"), contextlib.redirect_stderr(io.StringIO()):
            try:
                code = exam.main(["--target", card, "--root", tmp, "--probe", "budget", "--out", out, *extra])
            except SystemExit as e:
                code = e.code
        return code, [os.path.join(out, n) for n in os.listdir(out)], measured.called

    def test_known_faults_pass_and_new_ones_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, (base,), _ = self.run_main(tmp, "breaks")
            self.assertEqual(code, 1, "sin referencia, incumplir es un fallo")
            self.assertEqual(self.run_main(tmp, "breaks", "--baseline", base)[0], 0)
            self.assertEqual(self.run_main(tmp, "inconclusive", "--baseline", base)[0], 3)
            _, (good,), _ = self.run_main(tmp, "passes")
            self.assertEqual(self.run_main(tmp, "improvable", "--baseline", good)[0], 1)

    def test_another_wine_is_refused_even_if_the_card_says_the_same(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, (base,), _ = self.run_main(tmp, "passes")
            self.assertEqual(self.run_main(tmp, "passes", "--baseline", base, wine="12.0")[0], 2)

    def test_32_bits_need_their_card_and_their_own_baseline(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(exam, "program", lambda arch: __file__):
            self.assertEqual(self.run_main(tmp, "passes", "--arch", "i386")[::2], (2, False), "la ficha no los nombra")
            with mock.patch.object(exam, "read", lambda path: read(path)._replace(arch=["x86_64", "i386"])):
                code, (x86,), _ = self.run_main(tmp, "passes", "--arch", "i386")
                self.assertEqual(code, 0)
                self.assertEqual(self.run_main(tmp, "passes", "--arch", "i386", "--baseline", x86)[0], 0)
                self.assertEqual(self.run_main(tmp, "passes", "--baseline", x86)[::2], (2, False))
            with open(x86) as f:
                old = {k: v for k, v in json.load(f).items() if k != "arch"}
            with open(x86, "w") as f:
                json.dump(old, f)
            self.assertEqual(self.run_main(tmp, "passes", "--baseline", x86)[0], 0, "sin ese dato, es de 64 bits")

    def test_a_failure_of_memgov_is_not_a_fault_of_the_layer(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()):
            with mock.patch.object(exam, "table", side_effect=RuntimeError("x")):
                self.assertEqual(self.run_main(tmp, "passes")[0], exam.CRASHED)
            os.mkdir(tmp + "/closed", 0o555)
            self.assertEqual(self.run_main(tmp, "passes", "--out", tmp + "/closed")[::2], (2, False), "se sabe antes de medir")

    def test_a_full_disk_costs_one_repetition_and_not_the_exam(self):
        done = {"done": {"v": 1, "probe": "budget", "step": "done", "wine": "11.0"},
                "budget": {"hr": 0, "budget_mb": 8, "other_mb": 0, "cookie": 1, "told_at_once": 0, "notice_hr": 0, "other_hr": 0}}
        with mock.patch.object(exam, "run_once", side_effect=[(done, None), OSError(28, "No space left on device"), (done, None)]), \
                mock.patch.object(exam, "AT_ONCE", 1):
            got = exam.exam(None, "/", "", ["budget"], 3, 64, 1, 5, threading.Event(), 16384)["budget"]
        self.assertEqual([r["verdict"] for r in got["runs"]], ["passes", "inconclusive", "passes"])
        self.assertIn("No space left", got["runs"][1]["reason"])

    def test_wine_reported(self):
        def probes(*versions):
            return {"budget": {"runs": [{"steps": {} if v is None else {"done": {"wine": v}}} for v in versions]}}
        for versions, want in ((("11.0", "11.0"), "11.0"), (("11.0", None), "11.0"), ((None,), None), (("",), ""), (("11.0", "12.0"), None)):
            with self.subTest(versions):
                self.assertEqual(exam.wine_reported(probes(*versions)), want)

    def test_bad_baseline_stops_before_measuring(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, (base,), _ = self.run_main(tmp, "passes")
            with open(base) as f:
                report = json.load(f)
            other = os.path.join(tmp, "other.json")
            for bad in ({**report, "memgov": "0"}, {**report, "size_mb": 64}, {**report, "probes": {}},
                        {**report, "layer": "y"}, {"v": 1}, []):
                with self.subTest(bad):
                    with open(other, "w") as f:
                        json.dump(bad, f)
                    code, _, measured = self.run_main(tmp, "passes", "--baseline", other)
                    self.assertEqual((code, measured), (2, False))


if __name__ == "__main__":
    unittest.main()
