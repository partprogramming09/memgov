"""Juega solo un recorrido, sin límite y con límite por turnos, y compara la memoria de las dos formas."""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from . import compare, macos
from .observe import look, on_stop, writable
from .profile import ProfileError, read
from .text import show, t, tr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Octopath parado sin foco cambió un 0,5 % de la imagen en 1 s; jugando, un 16 % o más.
MOVED = 0.02
MIN_MOVING = 0.8
MIN_LAPS = 3
APPEAR_S = 250


class RouteError(Exception):
    pass


class ToolError(Exception):
    pass


def number(value, low, high):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high


def load_route(text):
    """→ (tamaño de pantalla o None, punto del clic de foco, pasos de inicio, pasos que se repiten)"""
    try:
        r = json.loads(text)
    except ValueError as e:
        raise RouteError(t("the route is not JSON: {why}", why=e))
    if not isinstance(r, dict) or set(r) - {"note", "size", "focus", "start", "loop"}:
        raise RouteError(t("a route only has note, size, focus, start and loop"))
    # sin size, sidescreen hace una pantalla donde quepa la ventana del juego
    size = r.get("size")
    if "size" in r and not (isinstance(size, str) and re.fullmatch(r"\d{3,4}x\d{3,4}", size)):
        raise RouteError(t("size is written like 1280x720"))
    focus, start, loop = r.get("focus"), r.get("start", []), r.get("loop")
    point = lambda v: isinstance(v, list) and len(v) == 2 and all(number(x, 0, 1) for x in v)
    if not point(focus):
        raise RouteError(t("focus is two fractions of the window, from 0 to 1"))
    if not isinstance(start, list) or not isinstance(loop, list) or not loop:
        raise RouteError(t("start and loop are lists, and loop has at least one step"))
    for s in start + loop:
        ok = isinstance(s, dict) and (
            set(s) == {"wait"} and number(s["wait"], 0, 120)
            or set(s) == {"text"} and isinstance(s["text"], str) and s["text"]
            or set(s) == {"click"} and point(s["click"])
            or set(s) == {"key", "until"} and all(isinstance(v, str) and v for v in s.values())
            or {"key"} <= set(s) <= {"key", "s", "times"} and isinstance(s["key"], str) and s["key"]
            and number(s.get("s", 0.1), 0.05, 30) and isinstance(s.get("times", 1), int) and number(s.get("times", 1), 1, 50))
        if not ok:
            raise RouteError(t("invalid step: {step}", step=s))
    if not any(s.get("s", 0) or s.get("wait") or s.get("key") for s in loop):
        raise RouteError(t("loop must last something: a key or a wait"))
    return size, focus, start, loop


def order(pairs):
    """Alterna quién va primero: así el calor o la caché no favorecen siempre al mismo lado."""
    return [side for i in range(pairs) for side in (("base", "limited") if i % 2 == 0 else ("limited", "base"))]


def why_invalid(changes, plays):
    """Cambio de imagen en cada vuelta → motivo para descartar la partida, o None. `plays`: el recorrido pulsa teclas"""
    if len(changes) < MIN_LAPS:
        return t("it only went round the route {n} times", n=len(changes))
    moving = sum(c >= MOVED for c in changes)
    # si el recorrido solo espera, una imagen quieta es lo normal
    if plays and moving < MIN_MOVING * len(changes):
        return t("the picture stood still in {still} of {n} rounds", still=len(changes) - moving, n=len(changes))
    return None


def why_unusable(report):
    """Motivo para dejar fuera un informe, o None: `compare` rechazaría la serie entera por uno solo."""
    if report["status"] != "measured" or not report["peak_mb"]:
        return report.get("reason") or t("not measured")
    if report["end"] != "timeout":
        return t("the game closed before the time was up")
    return None


def screen(*args, ok=(0,)):
    done = subprocess.run(["sidescreen", *map(str, args)], capture_output=True, text=True, timeout=150)
    if done.returncode not in ok:
        raise ToolError(f"sidescreen {args[0]}: {done.stderr.strip()}")
    try:
        return json.loads(done.stdout)
    except ValueError:
        raise ToolError(f"sidescreen {args[0]}: {done.stdout.strip()[-200:]!r}")


def play(observer, exe, route, shots, title, in_place=False):
    """Maneja el juego hasta que el observador lo cierra. → cambio de imagen en cada vuelta"""
    size, focus, start, loop = route
    name, others = os.path.basename(exe), {os.getpid(), observer.pid}
    running = lambda: observer.poll() is None
    until = time.monotonic() + APPEAR_S
    pids = []
    while running() and not pids and time.monotonic() < until:
        time.sleep(1)
        pids = look(lambda: macos.pids_running(name, others), [])
    if not pids:
        raise ToolError(t("the game never opened"))
    time.sleep(5)

    def press(key, hold=0.1):
        # sin foco el juego se pausa y se mediría una imagen quieta
        screen("click", *focus)
        screen("key", key, "--hold", hold)

    def press_until(key, text):
        # un menú que aún se está abriendo se traga la tecla
        for _ in range(12):
            press(key)
            try:
                return screen("wait", "--text", text, "--timeout", 4)
            except ToolError:
                if not running():
                    return
        raise ToolError(t("this text never appeared: {text}", text=text))

    def do(steps):
        for s in steps:
            if not running():
                return
            if "wait" in s:
                time.sleep(s["wait"])
            elif "text" in s:
                screen("wait", "--text", s["text"], "--timeout", 90)
            elif "click" in s:
                screen("click", *s["click"])
                time.sleep(0.4)
            elif "until" in s:
                press_until(s["key"], s["until"])
            else:
                for _ in range(s.get("times", 1)):
                    press(s["key"], s.get("s", 0.1))
                    time.sleep(0.4)

    changes, laps = [], 0
    # con el Mac bloqueado macOS no deja mover ventanas, pero las teclas y las capturas sí llegan
    where = ["--in-place"] if in_place else ["--size", size] if size else []
    try:
        # sidescreen 0.4.0+ admite adjuntar por nombre de proceso; si es una versión anterior, usa el PID
        screen("attach", "--name", name, *where, "--seconds", 7200)
    except ToolError:
        screen("attach", pids[-1], *where, "--seconds", 7200)
    try:
        screen("say", title)
        do(start)
        last = None
        while running():
            shot = os.path.join(shots, f"{laps:03}.png")
            screen("shot", shot)
            if last:
                changes.append(screen("diff", last, shot, ok=(0, 3))["different"])
            last, laps = shot, laps + 1
            do(loop)
    except ToolError:
        # que el juego se cierre a mitad de un paso es el final normal
        for _ in range(20):
            if not running():
                break
            time.sleep(1)
        else:
            raise
    finally:
        subprocess.run(["sidescreen", "stop"], capture_output=True, timeout=60)
    return changes


def one(side, a, route, folder, title):
    """→ (ruta del informe, motivo de descarte)"""
    if a.before:
        subprocess.run(a.before, shell=True, check=True, timeout=300)
    shots = os.path.join(folder, "shots")
    os.makedirs(shots)
    target = os.path.abspath(a.target_b or a.target) if side == "after" else os.path.abspath(a.target)
    root = os.path.abspath(a.root_b or a.root) if side == "after" else (os.path.abspath(a.root) if a.root else None)
    command = [sys.executable, "-m", "memgov.observe", "--target", target,
               *(["--launch", a.launch] if a.launch else ["--root", root]),
               "--timeout", str(a.timeout), "--out", folder]
    if side == "limited":
        command += ["--limit-mb", str(a.limit_mb)]
    with open(os.path.join(folder, "observe.log"), "w", encoding="utf-8") as log:
        observer = subprocess.Popen(command + [os.path.abspath(a.exe)] + a.args, cwd=ROOT, stdout=log,
                                    stderr=subprocess.STDOUT, start_new_session=True)
        try:
            changes = play(observer, a.exe, route, shots, title, a.in_place)
            observer.wait(60)
        finally:
            if observer.poll() is None:
                # el observador cierra el juego y quita el wrapper al recibir el aviso
                observer.send_signal(signal.SIGINT)
                try:
                    observer.wait(90)
                except subprocess.TimeoutExpired:
                    # matarlo dejaría el dxgi.dll en la carpeta del juego, y seguir mediría la partida siguiente con esta abierta
                    sys.exit(tr("the observer (process {pid}) does not close: the series stops here. Close the game and look at {folder}",
                                pid=observer.pid, folder=folder))
    reports = [f for f in os.listdir(folder) if f.endswith(".json")]
    if not reports:
        return None, t("the observer left no report (see observe.log)")
    path = os.path.join(folder, reports[0])
    try:
        with open(path, encoding="utf-8") as f:
            report = json.load(f)
    except ValueError:
        # el disco se llenó mientras se escribía
        return None, t("the report is cut")
    return path, why_unusable(report) or why_invalid(changes, any("key" in s for s in route[3]))


def main(argv=None):
    p = argparse.ArgumentParser(prog="memgov.auto", description=tr("Plays a route by itself, without and with a limit in turns, and compares the memory of both."))
    p.add_argument("--target", required=True, help=tr("card of the layer (layers/*.json)"))
    p.add_argument("--root", help=tr("folder where it is installed; not needed with --launch"))
    p.add_argument("--target-b", help=tr("second layer card, to compare two versions or layers instead of using --limit-mb"))
    p.add_argument("--root-b", help=tr("folder of the second version or layer, to compare A vs B"))
    p.add_argument("--launch", help=tr("command that opens the game another way, such as Steam"))
    p.add_argument("--route", required=True, help=tr("route of the game (routes/*.json)"))
    p.add_argument("--limit-mb", type=int, default=1024)
    p.add_argument("--pairs", type=int, default=2, help=tr("sessions of each side, 1 to 10"))
    p.add_argument("--timeout", type=int, default=300, help=tr("seconds per session, loading included"))
    p.add_argument("--before",
                   help=tr("command that leaves everything the same before each session, such as restoring the saved games"))
    p.add_argument("--in-place", action="store_true",
                   help=tr("leave the window on your own screen: needed while the Mac is locked, when macOS does not let windows be moved"))
    p.add_argument("--out", default="results/auto")
    p.add_argument("exe")
    p.add_argument("args", nargs=argparse.REMAINDER)
    a = p.parse_args(argv)
    if bool(a.root) == bool(a.launch):
        p.error(tr("one of --root and --launch is needed, not both"))
    if not 1 <= a.pairs <= 10:
        p.error(tr("{option} goes from {low} to {high}", option="--pairs", low=1, high=10))
    if not 60 <= a.timeout <= 7200:
        p.error(tr("{option} goes from {low} to {high}", option="--timeout", low=60, high=7200))
    if not 256 <= a.limit_mb <= 65536:
        p.error(tr("{option} goes from {low} to {high}", option="--limit-mb", low=256, high=65536))
    if not shutil.which("sidescreen"):
        p.error(tr("sidescreen is not in the PATH: it presses the keys and looks at the screen"))
    try:
        with open(a.route, encoding="utf-8") as f:
            route = load_route(f.read())
        read(a.target)
        if a.target_b:
            read(a.target_b)
        writable(a.out)
    except (OSError, UnicodeDecodeError, RouteError, ProfileError) as e:
        p.error(show(e))
    if not os.path.isfile(a.exe):
        p.error(tr("{path} does not exist", path=a.exe))
    build_mode = bool(a.root_b or a.target_b)
    if build_mode and a.launch:
        p.error(tr("--root-b and --target-b cannot be used with --launch"))
    # así una orden de cerrar pasa por la misma limpieza que Ctrl+C
    on_stop(signal.default_int_handler)
    out = os.path.abspath(tempfile.mkdtemp(prefix=time.strftime("%Y%m%d-%H%M%S-"), dir=a.out))
    names = ("before", "after") if build_mode else ("base", "limited")
    good = {names[0]: [], names[1]: []}
    turns = [names[0] if s == "base" else names[1] for s in order(a.pairs)]
    for i, side in enumerate(turns, 1):
        folder = os.path.join(out, f"{i}-{side}")
        os.makedirs(folder)
        if build_mode:
            label = tr("version A") if side == "before" else tr("version B")
        else:
            label = tr("the game believes there are {mb} MB", mb=a.limit_mb) if side == "limited" else tr("no limit")
        title = tr("Session {i} of {n}", i=i, n=2 * a.pairs) + ": " + label
        print(f"{time.strftime('%H:%M:%S')} {title}", flush=True)
        try:
            path, bad = one(side, a, route, folder, title)
        except (ToolError, subprocess.SubprocessError) as e:
            path, bad = None, e
        if bad:
            print("  " + tr("discarded: {why}", why=show(bad)), flush=True)
            continue
        with open(path, encoding="utf-8") as f:
            print("  " + tr("valid: {mb} MB", mb=json.load(f)["peak_mb"]), flush=True)
        good[side].append(path)
    print(tr("screenshots and reports: {folder}", folder=out))
    if not all(good.values()):
        print(tr("inconclusive: one side has no valid session"))
        return 3
    if build_mode:
        return compare.main(["--before", *good["before"], "--after", *good["after"]])
    return compare.main(["--base", *good["base"], "--limited", *good["limited"]])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(tr("interrupted: game closed, no comparison"))
