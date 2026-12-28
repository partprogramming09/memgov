import contextlib
import errno
import io
import os
import subprocess
import sys
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from memgov import exam, macos, observe
from memgov.judge import judge
from tests.test_exam import MARK, by_name, run

GAME = "7 Z:\\j\\game.exe\n"
ps = lambda out="", code=0: SimpleNamespace(stdout=out, stderr="", returncode=code)
BLIND = macos.Unreadable("no answer")


@mock.patch.object(macos.time, "sleep")
class ProcessesTest(unittest.TestCase):
    def test_a_ps_that_fails_is_asked_again(self, _):
        for name, answers in (("error", [ps(code=1), ps(GAME)]), ("empty", [ps(""), ps(GAME)]), ("slow", [subprocess.TimeoutExpired("ps", 1), ps(GAME)]),
                              ("no room to open it", [BlockingIOError(errno.EAGAIN, "fork"), ps(GAME)])):
            with self.subTest(name), mock.patch("memgov.macos.subprocess.run", side_effect=answers):
                self.assertEqual(macos.pids_running("game.exe", set()), [7])

    def test_a_ps_that_never_answers_is_not_zero_processes(self, _):
        with mock.patch("memgov.macos.subprocess.run", return_value=ps(GAME, 1)), self.assertRaises(macos.Unreadable):
            macos.pids_running("game.exe", set())

    def test_healthy_answers(self, _):
        for name, rows, want in (("not open", "1 /sbin/launchd\n", []), ("a line cut by the name of another program", "1 sh\nx y\\game.exe\n" + GAME, [7])):
            with self.subTest(name), mock.patch("memgov.macos.subprocess.run", return_value=ps(rows)):
                self.assertEqual(macos.pids_running("game.exe", set()), want)


class OtherSystemTest(unittest.TestCase):
    def test_says_so_instead_of_a_traceback(self):
        with mock.patch.object(macos.sys, "platform", "linux"):
            for read in (macos.swap_used_mb, macos.pressure, macos.machine, lambda: macos.usage(1)):
                with self.assertRaisesRegex(macos.Unreadable, "only on a Mac"):
                    read()


@unittest.skipUnless(sys.platform == "darwin", "pregunta a macOS")
class RealMacTest(unittest.TestCase):
    def test_a_tool_that_fails_is_not_an_empty_answer(self):
        for name, failure in (("error", subprocess.CalledProcessError(1, "x")), ("slow", subprocess.TimeoutExpired("x", 1)), ("absent", FileNotFoundError())):
            with self.subTest(name), mock.patch("memgov.macos.subprocess.run", side_effect=failure), self.assertRaises(macos.Unreadable):
                macos.machine()

    def test_reads_this_mac(self):
        self.assertGreater(macos.usage(os.getpid())[0], 0)
        self.assertIsNone(macos.usage(999_999))
        self.assertIn(macos.pressure(), (1, 2, 4))
        self.assertGreater(macos.machine()["ram_mb"], 1024)
        with self.assertRaises(macos.Unreadable):
            macos._sysctl(b"memgov.nothing", 8)

    @unittest.skipIf(os.geteuid() == 0, "root lee todos")
    def test_a_process_it_may_not_read_is_not_a_closed_one(self):
        with self.assertRaises(macos.Unreadable):
            macos.usage(1)


class UsageTest(unittest.TestCase):
    def test_disk_is_unknown_while_a_process_cannot_be_read(self):
        # (MB, bytes) de cada proceso en cada vuelta
        rounds = [{1: (5, 100), 2: (9, 100)}, {1: (5, 100), 2: BLIND}, {1: (5, 150), 2: (9, 300)}, {1: (5, 150)}]
        want = [(9, 0), (5, None), (9, 250), (5, 250)]
        usage, got = observe.Usage(), []
        for now in rounds:
            def read(pid):
                if now.get(pid) is BLIND:
                    raise BLIND
                return now.get(pid)
            with mock.patch.object(macos, "usage", read):
                got.append(usage.update([1, 2]))
        self.assertEqual(got, want)


class ObserveTest(unittest.TestCase):
    """Un juego de mentira: lo que falle al leer macOS no corta la partida ni acusa a nadie."""

    def record(self, pids=lambda *_: [os.getpid()], swap=lambda: 0, seconds=1.2):
        with mock.patch.multiple(macos, pids_running=mock.Mock(side_effect=pids), swap_pages_read=mock.Mock(side_effect=swap),
                                 pressure=lambda: 1, usage=lambda pid: (5, 0)), mock.patch.object(observe, "close"):
            return observe.record([sys.executable, "-c", f"import time; time.sleep({seconds})"], dict(os.environ), __file__, 20, threading.Event())

    def test_a_reading_that_fails_leaves_a_gap(self):
        begun = time.monotonic()

        def swap():
            if 0.3 < time.monotonic() - begun < 0.8:
                raise BLIND
            return 0
        samples, end, _ = self.record(swap=swap)
        self.assertEqual(end, "exit")
        gap, at = max((b.t_ms - a.t_ms, a.t_ms) for a, b in zip(samples, samples[1:]))
        self.assertGreater(gap, 400)
        frames = [at - 1600 + 16 * n for n in range(101)] + [at + 200, at + 216]
        self.assertEqual([s.label for s in judge(frames, samples).stutters], ["inconclusive"])

    def test_a_ps_that_fails_midway_keeps_the_known_processes(self):
        answers = iter([[], [os.getpid()]])

        def pids(*_):
            try:
                return next(answers)
            except StopIteration:
                raise BLIND
        samples, end, _ = self.record(pids, seconds=2.5)
        self.assertEqual((end, samples[-1].footprint_mb), ("exit", 5))

    def test_closing_blind_says_so_and_keeps_the_report(self):
        with contextlib.redirect_stderr(io.StringIO()) as said:
            observe.close(mock.Mock(side_effect=BLIND))
        self.assertIn("could not check", said.getvalue())


@mock.patch.object(exam, "READ_EVERY_S", 0.05)
class ExamTest(unittest.TestCase):
    def test_a_failed_reading_never_judges_the_layer(self):
        def blind(*_):
            raise BLIND
        for name, change, why in (("memory", {"usage": blind}, "memory use could not be read"), ("closed", {"usage": lambda _: None}, "memory use could not be read"),
                                  ("processes", {"pids_running": blind}, "no answer")):
            for mode in ("frees", "keeps"):
                with self.subTest(name, mode=mode), mock.patch.multiple(macos, **{"pids_running": by_name, **change}), \
                        contextlib.redirect_stderr(io.StringIO()):
                    verdict, reason = run(mode)
                    self.assertEqual(verdict, "inconclusive", reason)
                    self.assertIn(why, reason)
        self.assertEqual(by_name(MARK, None), [])


if __name__ == "__main__":
    unittest.main()
