import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from memgov import observe
from memgov.judge import Sample
from memgov.observe import curve, end_launcher, graphics, save, silent_end


class CurveTest(unittest.TestCase):
    def test_one_value_per_period(self):
        samples = [Sample(t * 1000.0, 0, 0, 1, t) for t in range(0, 26)]
        self.assertEqual(curve(samples), [0, 10, 20])


class SilentEndTest(unittest.TestCase):
    def test_seconds_open_after_the_last_picture(self):
        open_until = lambda end: [Sample(t * 1000.0, 0, 0, 1, 500 if t <= end else 0) for t in range(61)]
        for name, last_ms, samples, want in (("frozen", 10_000, open_until(60), 50), ("closed at once", 10_000, open_until(10), 0),
                                             ("the last picture is newer", 60_020, open_until(60), 0), ("memory not read", 10_000, open_until(-1), None)):
            with self.subTest(name):
                self.assertEqual(silent_end([0.0, last_ms], samples), want)
        self.assertIsNone(silent_end([], open_until(60)))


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


@mock.patch.object(observe.macos, "pressure", lambda: 1)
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


class BlindTest(unittest.TestCase):
    def test_a_mac_that_does_not_answer_leaves_the_game_as_it_was(self):
        card = os.path.join(os.path.dirname(os.path.dirname(observe.__file__)), "layers", "mullion.json")
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("game.exe", "wrapper.dll"):
                open(os.path.join(tmp, name), "w").close()
            with mock.patch.object(observe, "WRAPPER", tmp + "/wrapper.dll"), mock.patch.object(observe.macos, "pressure", lambda: 1), \
                    mock.patch.object(observe.macos, "pids_running", side_effect=observe.macos.Unreadable("x")), \
                    mock.patch("signal.signal"), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(observe.main(["--target", card, "--launch", "false", "--out", tmp + "/out", tmp + "/game.exe"]), 3)
            self.assertEqual(sorted(os.listdir(tmp)), ["game.exe", "out", "wrapper.dll"])


def program(machine=0x14C, at=128, dotnet=None):
    """Un .exe de una sección; `dotnet`: las opciones de su cabecera .NET"""
    options = bytearray(224)
    options[92:96] = (16).to_bytes(4, "little")
    if dotnet is not None:
        options[208:212] = (0x2010).to_bytes(4, "little")
    section = bytes(12) + b"".join(n.to_bytes(4, "little") for n in (0x2000, 512, at + 512)) + bytes(16)
    head = b"PE\0\0" + machine.to_bytes(2, "little") + (1).to_bytes(2, "little") + bytes(12) + (224).to_bytes(2, "little") + bytes(2) + options + section
    return b"MZ" + bytes(58) + at.to_bytes(4, "little") + bytes(at - 64) + head.ljust(512, b"\0") + bytes(16 + 16) + (dotnet or 0).to_bytes(4, "little")


class ArchTest(unittest.TestCase):
    def test_reads_the_header_of_the_program(self):
        for name, content, want in (("32", program(), True), ("64", program(0x8664), False), ("arm", program(0xAA64), False), ("a long start", program(at=9000), True),
                                    (".NET for any", program(dotnet=1), False), (".NET that asks for 32", program(dotnet=3), True),
                                    ("empty", b"", False), ("short", b"MZ", False), ("text", b"#!/bin/sh\n" * 20, False)):
            with self.subTest(name), tempfile.NamedTemporaryFile() as f:
                f.write(content)
                f.flush()
                self.assertEqual(observe.is_32bit(f.name), want)


class WrapperTest(unittest.TestCase):
    def test_each_program_gets_the_dll_it_can_load(self):
        for content, want in ((program(), "dxgi32.dll"), (program(0x8664), "dxgi.dll"), (program(0xAA64), "dxgiarm64.dll"), (b"MZ", "dxgi.dll"), (b"", "dxgi.dll")):
            with self.subTest(want), tempfile.NamedTemporaryFile() as f:
                f.write(content)
                f.flush()
                self.assertEqual(os.path.basename(observe.wrapper_for(f.name)), want)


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
