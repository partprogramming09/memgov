#!/usr/bin/env python3
"""Enseña en una ventana la memoria de una prueba del examen mientras corre. Es para mirar: el veredicto lo da `memgov exam`."""
import argparse
import os
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from memgov import exam, macos  # noqa: E402
from memgov.observe import end_launcher, on_stop  # noqa: E402
from memgov.profile import ProfileError, load  # noqa: E402
from memgov.verdict import LAPS, judge  # noqa: E402

EXAMPLES = {"levels": ("03", "reload"), "shaders": ("04", "shaders"), "leaks": ("05", "cycles")}
SIZE_MB, TIMEOUT_S = 256, 90
# una barra por lectura; pasado el ancho de la ventana (1280) no cabrían más
MOST_BARS = 1200
# con una escala menor, los 2 MB que baila el consumo quieto parecerían una fuga
LAPS_TOP_MB = 64


class Bars:
    """Lecturas en MB y pasos del examen → líneas «barra MB esperado» para la ventana.

    El cambio de nivel cuenta lo que sube desde el principio; las vueltas, todo lo que ocupa el programa.
    """

    def __init__(self, levels, write):
        self.levels, self.write, self.count = levels, write, 0
        self.top = 0
        self.grow(2 * SIZE_MB if levels else LAPS_TOP_MB)

    def grow(self, mb):
        # de doble en doble: si la escala siguiera a cada lectura, las barras no pararían quietas
        while mb > self.top:
            self.top = self.top * 2 or mb
            self.write(f"top {self.top}")

    def __call__(self, mb, steps):
        if self.levels:
            base = steps.get("empty", {}).get("mb")
            if not base or base[-1] is None or self.count >= MOST_BARS:
                return
            more = max(0, mb - base[-1])
            self.grow(more)
            # mientras carga el primer nivel no sobra nada: el tope esperado es un nivel entero
            self.write(f"{self.count} {more} {SIZE_MB}")
            self.count += 1
            return
        done = [lap for lap in LAPS if (steps.get(lap, {}).get("mb") or [None])[-1] is not None]
        if not done or len(done) == len(LAPS):
            return
        self.lap(len(done) - 1, mb, steps)

    def lap(self, bar, mb, steps):
        # la primera vuelta llena las reservas con tope, y es legal; lo que suba después es lo que sobra
        self.grow(mb)
        self.write(f"{bar} {mb} {steps['lap1']['mb'][-1] if bar else mb}")

    def settle(self, steps):
        """El valor quieto de cada vuelta, que es el que usa el examen: durante la vuelta todo sigue vivo."""
        for bar, lap in enumerate(LAPS[1:]):
            if steps[lap]["mb"][-1] is not None:
                self.lap(bar, steps[lap]["mb"][-1], steps)


def main():
    p = argparse.ArgumentParser(description="Draws the memory of a probe of the exam while it runs, read from outside the program.")
    p.add_argument("example", choices=list(EXAMPLES))
    p.add_argument("--target", required=True, help="card of the layer (layers/*.json)")
    p.add_argument("--root", required=True, help="folder where it is installed")
    p.add_argument("--dx", choices=("11", "12"), default="12")
    p.add_argument("--seconds", type=int, default=0, help="how long the window stays at the end (0: until you close it)")
    p.add_argument("--picture", help="file .bmp for the drawing")
    a = p.parse_args()
    if not 0 <= a.seconds <= 3600:
        p.error("--seconds goes from 0 to 3600")
    try:
        with open(a.target, encoding="utf-8") as f:
            layer = load(f.read())
    except (OSError, ProfileError) as e:
        p.error(str(e))
    number, probe = EXAMPLES[a.example][0], EXAMPLES[a.example][1] + a.dx
    if probe not in exam.offered(layer.api) or "d3d12" not in layer.api:
        p.error("the card says that layer has no DX12, and the window needs it")
    root, window = os.path.abspath(a.root), os.path.join(HERE, "build", "gallery.exe")
    for path in (window, exam.EXAM, layer.command(root, "x")[0]):
        if not os.path.isfile(path):
            p.error(f"{path} is missing")
    picture = os.path.abspath(a.picture) if a.picture else ""
    stop, over = threading.Event(), threading.Event()
    on_stop(lambda *_: stop.set())
    windows = lambda path: "Z:" + path.replace("/", "\\")
    with tempfile.TemporaryDirectory(prefix="memgov-gallery-") as tmp:
        path = os.path.join(tmp, "readings.txt")
        with open(path, "x", encoding="ascii", buffering=1) as f:
            write = lambda line: f.write(line + "\n")
            bars = Bars(a.example == "levels", write)
            shown = subprocess.Popen(layer.command(root, window) + ["watch", str(a.seconds), windows(picture or os.path.join(tmp, "picture.bmp")), windows(path)],
                                     env={**os.environ, **layer.environment(root)}, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

            def closed():
                # cerrar la ventana es pedir que pare
                shown.wait()
                if not over.is_set():
                    stop.set()

            threading.Thread(target=closed, daemon=True).start()
            try:
                steps, cut = exam.run_once(layer, root, exam.EXAM, probe, SIZE_MB, 7, TIMEOUT_S, stop, seen=bars)
                over.set()
                if stop.is_set():
                    print("stopped before the end", file=sys.stderr)
                    return 3
                verdict, reason = (exam.UNKNOWN, cut) if cut else judge(probe, SIZE_MB, steps, macos.machine()["ram_mb"])
                if a.example != "levels" and not cut and all(lap in steps for lap in LAPS):
                    bars.settle(steps)
                # una sola vez no basta para afirmar nada: por eso el título lo llama «one run»
                write(f"end {number} {a.example} (DX{a.dx}), top {bars.top} MB, one run: {verdict}, {reason}"[:240].replace("→", ">").encode("ascii", "replace").decode())
                while shown.poll() is None and not stop.is_set():
                    stop.wait(0.2)
                return 0 if shown.poll() == 0 and not cut else 3
            finally:
                end_launcher(shown)


if __name__ == "__main__":
    sys.exit(main())
