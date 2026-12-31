"""Lo que pasa cuando algo sale mal a mitad: memgov de verdad, en otro proceso, con una capa de mentira."""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# se presenta en la lista de procesos como lo hace un juego en Wine
GAME = "bash -c 'exec -a \"Z:\\\\j\\\\$0\" sleep {s}' {name}"


@unittest.skipUnless(sys.platform == "darwin", "observe solo mide en un Mac")
class TroubleTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp, self.name = folder.name, f"memgov-trouble-{os.getpid()}.exe"
        self.folder = os.path.join(self.tmp, "game")
        # copia de memgov con un wrapper de mentira: compilarlo no hace falta para esto
        shutil.copytree(os.path.join(ROOT, "memgov"), os.path.join(self.tmp, "memgov"), ignore=shutil.ignore_patterns("__pycache__"))
        for made in (self.folder, os.path.join(self.tmp, "build")):
            os.mkdir(made)
        for path in (os.path.join(self.folder, self.name), os.path.join(self.tmp, "build", "dxgi.dll")):
            open(path, "w").close()
        self.addCleanup(subprocess.run, ["pkill", "-f", self.name], stdout=subprocess.DEVNULL)

    def start(self, wine="", *options, launch=None, env=None, before=()):
        card = {"id": "x", "graphics_version": "1", "wine_version": "1", "launch": ["{root}/wine", "{exe}"], "api": ["d3d11"], "arch": ["x86_64"], "wrapper": "yes", "env": env or {}}
        with open(os.path.join(self.tmp, "card.json"), "w") as f:
            json.dump(card, f)
        with open(os.path.join(self.tmp, "wine"), "w") as f:
            f.write("#!/bin/bash\n" + wine + "\n")
        os.chmod(f.name, 0o755)
        way = ["--launch", launch] if launch else ["--root", self.tmp]
        return subprocess.Popen([*before, sys.executable, "-m", "memgov.observe", "--target", "card.json", *way, *options, os.path.join(self.folder, self.name)],
                                cwd=self.tmp, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env={**os.environ, "MEMGOV_LANG": "en"})

    def game(self, seconds):
        return GAME.format(s=seconds, name=self.name)

    def report(self):
        folder = os.path.join(self.tmp, "results")
        (name,) = [f for f in os.listdir(folder) if f.endswith(".json")]
        with open(os.path.join(folder, name)) as f:
            return json.load(f)

    def wait_for_dll(self):
        until = time.monotonic() + 10
        while not os.path.exists(os.path.join(self.folder, "dxgi.dll")):
            self.assertLess(time.monotonic(), until, "no empezó a medir")
            time.sleep(0.05)
        time.sleep(0.5)

    def assertClean(self):
        self.assertEqual(os.listdir(self.folder), [self.name])
        left = subprocess.run(["pgrep", "-f", f"^Z:.*{self.name}"], capture_output=True, text=True).stdout
        self.assertEqual(left, "", "el juego sigue abierto")

    def test_closing_the_terminal_cleans_up(self):
        process = self.start("exec " + self.game(30))
        self.wait_for_dll()
        process.send_signal(signal.SIGHUP)
        process.communicate(timeout=30)
        self.assertEqual(self.report()["end"], "interrupted")
        self.assertClean()

    def test_nohup_goes_on(self):
        process = self.start("exec " + self.game(30), "--timeout", "5", before=["nohup"])
        self.wait_for_dll()
        process.send_signal(signal.SIGHUP)
        process.communicate(timeout=30)
        self.assertEqual(self.report()["end"], "timeout")
        self.assertClean()

    def test_the_game_outlives_its_launcher(self):
        begun = time.monotonic()
        self.start(self.game(4) + " &").communicate(timeout=30)
        self.assertGreater(time.monotonic() - begun, 3.5)
        self.assertEqual(self.report()["end"], "exit")
        self.assertClean()

    def test_the_command_that_opens_the_game_may_stay(self):
        self.start("", "--timeout", "5", launch=self.game(4) + "; sleep 1").communicate(timeout=30)
        self.assertEqual(self.report()["end"], "exit")
        self.assertClean()

    def test_a_command_that_fails_after_opening_the_game(self):
        self.start("", "--timeout", "5", launch=f"(sleep 1; {self.game(30)}) & exit 1").communicate(timeout=30)
        self.assertEqual(self.report()["end"], "timeout")
        self.assertClean()

    def test_what_cannot_work_is_said_without_a_python_error(self):
        os.mkdir(os.path.join(self.tmp, "closed"), 0o555)
        for name, options, launch, code, why in (("the command fails", (), "exit 7", 3, "exit status 7"), ("closed folder", ("--out", "closed"), None, 2, "--out")):
            with self.subTest(name):
                process = self.start("exit 0", *options, launch=launch)
                _, said = process.communicate(timeout=30)
                self.assertEqual(process.returncode, code, said)
                self.assertIn(why, said)
                self.assertNotIn("Traceback", said)
                self.assertClean()

    def test_the_card_keeps_its_overrides(self):
        _, said = self.start('echo "[$WINEDLLOVERRIDES]" >&2', env={"WINEDLLOVERRIDES": "d3d11=n"}).communicate(timeout=30)
        self.assertIn("[d3d11=n;dxgi=n,b]", said)


class BaselineScriptTest(unittest.TestCase):
    def test_a_baseline_that_cannot_be_saved_is_refused_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.mkdir(tmp + "/bin")
            for tool in ("wine", "wineserver"):
                with open(f"{tmp}/bin/{tool}", "w") as f:
                    f.write(f"#!/bin/sh\necho ran >>{tmp}/ran\n")
                os.chmod(f.name, 0o755)
            os.mkdir(tmp + "/closed")
            open(tmp + "/closed/base.json", "w").close()
            os.chmod(tmp + "/closed", 0o555)
            command = ["bash", ROOT + "/examples/check-layer.sh", ROOT + "/layers/mullion.json", tmp]
            self.assertNotIn("cannot save", subprocess.run([*command, tmp + "/closed/base.json"], capture_output=True, text=True).stderr, "comparar no escribe ahí")
            os.remove(tmp + "/ran")
            for baseline in (tmp + "/missing/base.json", tmp):
                with self.subTest(baseline):
                    done = subprocess.run([*command, baseline], capture_output=True, text=True)
                    self.assertEqual((done.returncode, os.path.exists(tmp + "/ran")), (2, False), done.stderr)


if __name__ == "__main__":
    unittest.main()
