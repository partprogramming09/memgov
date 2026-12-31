import json
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from memgov import auto, macos
from memgov.auto import RouteError, load_route, order, why_invalid, why_unusable

GOOD = {"focus": [0.5, 0.7], "start": [{"wait": 1}, {"text": "Continuar"}, {"key": "return", "until": "Cargar"}], "loop": [{"key": "a", "s": 3, "times": 2}]}


class RouteTest(unittest.TestCase):
    def test_good_route(self):
        self.assertEqual(load_route(json.dumps(GOOD)), (None, GOOD["focus"], GOOD["start"], GOOD["loop"]))

    def test_bad_routes(self):
        for change in ({"focus": [2, 0]}, {"focus": None}, {"loop": []}, {"loop": [{"wait": 0}]}, {"loop": [{"click": [0.5, 0.5]}]}, {"loop": [{"click": [2, 0]}, {"wait": 1}]}, {"size": "grande"}, {"size": None}, {"loop": "a"}, {"extra": 1},
                       {"start": [{"key": "a", "s": 99}]}, {"start": [{"key": "a", "times": 0}]}, {"start": [{"text": ""}]},
                       {"start": [{"wait": True}]}, {"start": ["a"]},
                       {"start": [{"key": "a", "until": ""}]}, {"start": [{"key": "a", "until": "b", "s": 1}]}):
            with self.subTest(change), self.assertRaises(RouteError):
                load_route(json.dumps({**GOOD, **change}))
        for text in ("{", "[]"):
            with self.subTest(text), self.assertRaises(RouteError):
                load_route(text)


class RunningTest(unittest.TestCase):
    def test_only_the_game_itself(self):
        rows = "\n".join(["1 Z:\\juegos\\Game.exe -x", "2 game.exe obey", "3 /opt/wine/bin/wine /juegos/Game.exe", "4 sh go.sh game.exe",
                          "5 python3 -m memgov.observe game.exe", "6 mygame.exe", "7 Z:\\juegos\\Game.exe",
                          "8 C:\\j\\game.exe-helper", "9 C:\\j\\game.exe.bak\\other.exe", "10 C:\\j\\launcher.exe C:\\j\\game.exe",
                          "11 C:\\Program Files\\j\\game.exe -w", "12 \"C:\\j\\game.exe\" -w", "13 C:\\game.exe.d\\game.exe"])
        with mock.patch("memgov.macos.subprocess.run", return_value=SimpleNamespace(stdout=rows, returncode=0)):
            self.assertEqual(macos.pids_running("game.exe", {7}), [1, 2, 11, 12, 13])


class SessionTest(unittest.TestCase):
    def test_a_stuck_observer_ends_the_series(self):
        # seguir mediría la partida siguiente con el juego anterior aún abierto
        observer = mock.Mock(**{"poll.return_value": None, "wait.side_effect": subprocess.TimeoutExpired("observe", 1)})
        a = SimpleNamespace(before=None, launch="x", target="t", root=None, timeout=60, limit_mb=512, exe="game.exe", args=[], in_place=False)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(auto.subprocess, "Popen", return_value=observer), \
                mock.patch.object(auto, "play", return_value=[]), self.assertRaises(SystemExit):
            auto.one("base", a, (None, [0, 0], [], []), folder, "")
        observer.kill.assert_not_called()

    def test_a_report_cut_by_a_full_disk_costs_one_session(self):
        observer = mock.Mock(**{"poll.return_value": 0})
        a = SimpleNamespace(before=None, launch="x", target="t", root=None, timeout=60, limit_mb=512, exe="game.exe", args=[], in_place=False)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(auto.subprocess, "Popen", return_value=observer), \
                mock.patch.object(auto, "play", return_value=[]):
            with open(folder + "/r.json", "w") as f:
                f.write('{"status": "meas')
            self.assertEqual(auto.one("base", a, (None, [0, 0], [], []), folder, ""), (None, "the report is cut"))

    def test_where_the_window_goes(self):
        route = ("1280x720", [0.5, 0.5], [], [{"wait": 1}])
        for in_place, size, expected in ((False, "1280x720", ["--size", "1280x720"]), (False, None, []), (True, "1280x720", ["--in-place"])):
            # el juego se cierra justo después de colocar la ventana
            observer = mock.Mock(pid=1, **{"poll.side_effect": [None, None, 0, 0]})
            with self.subTest(in_place=in_place, size=size), mock.patch.object(auto.time, "sleep"), mock.patch.object(auto, "look", return_value=[7]), \
                    mock.patch.object(auto, "screen") as screen, mock.patch.object(auto.subprocess, "run"):
                auto.play(observer, "game.exe", (size, *route[1:]), "", "", in_place)
                self.assertEqual(list(screen.call_args_list[0].args), ["attach", "--name", "game.exe", *expected, "--seconds", 7200])

    def test_sides_take_turns_going_first(self):
        self.assertEqual(order(2), ["base", "limited", "limited", "base"])

    def test_one_bad_report_is_left_out(self):
        # compare rechaza la serie entera si uno solo no vale
        good = {"status": "measured", "peak_mb": 900, "end": "timeout"}
        for change, why in (({}, None), ({"status": "not measured", "reason": "the wrapper was never loaded"}, "the wrapper was never loaded"),
                            ({"peak_mb": None}, "not measured"), ({"end": "exit"}, "the game closed before the time was up"),
                            ({"end": "interrupted"}, "the game closed before the time was up")):
            with self.subTest(change):
                self.assertEqual(why_unusable({**good, **change}), why)

    def test_only_moving_games_count(self):
        for changes, plays, valid in (([0.3] * 10, True, True), ([0.3] * 8 + [0.005] * 2, True, True),
                                      ([0.3] * 7 + [0.005] * 3, True, False), ([0.005] * 10, True, False),
                                      ([0.3] * 2, True, False), ([], True, False),
                                      ([0.005] * 10, False, True), ([0.005] * 2, False, False)):
            with self.subTest(changes, plays=plays):
                self.assertEqual(why_invalid(changes, plays) is None, valid)


if __name__ == "__main__":
    unittest.main()
