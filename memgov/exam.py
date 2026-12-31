"""Examina una capa: ¿devuelve la memoria que un juego suelta y dice la verdad sobre su contenido?"""
import argparse
import contextlib
import glob
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from . import FORMAT, VERSION, live, macos
from .observe import close, end_launcher, measurement_lock, on_stop, save, temporary_prefix, writable
from .profile import ProfileError, read
from .text import cause, show, t, tr
from .verdict import (GROUPS, KEPT, LAPS, LETS_GO, LIGHT_MB, MODES, OK, PROBES, UNKNOWN, MessageError, NotComparable, check, diff, exit_code, gate, judge, select_probes, together)

EXAM = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", "exam.exe")
# tipo de programa → lo que se añade al nombre del nuestro
ARCHS = {"x86_64": "", "i386": "32", "aarch64": "arm64"}
# más a la vez harían que unas pruebas retrasaran a otras
AT_ONCE = 3
# hay Wine que se cuelga si varios programas arrancan a la vez (medido: 10 de 118 aperturas de tres; de uno en uno, 0 de 100);
# pasado el máximo se deja abrir al siguiente, para que uno atascado no frene a los demás
OPENING, OPENING_MAX_S = threading.Lock(), 20
READ_AT_S = (0, 1, 5)
# hay capas que sueltan los restos de la carga varios segundos después: contarlos sería regalarles un «devolvió»
READ_EVERY_S, STEADY_READS, STEADY_MB, STEADY_MAX_S = 1, 7, 2, 25
# hay capas que devuelven lo destruido poco a poco, durante más de un minuto: leer solo a los 5 s diría «lo conserva»
SLOW_EVERY_S, SLOW_READS, SLOW_MAX_S = 5, 5, 120
# si el lanzador se va antes que la prueba, lo que tarda en verse o en terminar de escribir
GONE_S = 3
# aparte del 1, que significa que la capa incumple: un fallo de memgov no dice nada de ella
CRASHED = 4
INTERRUPTED = t("it was interrupted")
PLAIN = {"mem_reset": t("Ordinary memory the game no longer needs"), "offer_texture": t("Textures the game lends (DX11)"),
         "offer_buffer": t("Data the game lends (DX11)"), "destroy11": t("Destroyed textures (DX11)"),
         "destroy12": t("Destroyed textures (DX12)"),
         "reload11": t("Change of level: release and load in a row (DX11)"),
         "reload12": t("Change of level: release and load in a row (DX12)"),
         "evict12": t("Textures the game sets aside (DX12)"),
         "cycles11": t("Small things made and let go hundreds of times (DX11)"),
         "cycles12": t("Small things made and let go hundreds of times (DX12)"),
         "shaders11": t("Different shaders made and let go (DX11)"),
         "shaders12": t("Different shaders made and let go (DX12)"),
         "pipelines12": t("Graphics pipelines with input layouts made and let go (DX12)"),
         "samplers12": t("2048 ways of reading a texture at once (DX12)"),
         "timestamps12": t("40 query heaps for GPU times at once (DX12)"),
         "record12": t("Long command lists recorded and let go (DX12)"),
         "indirect12": t("Draws the GPU counts by itself, in lists the game keeps (DX12)"),
         "budget": t("How much memory it tells the game there is")}


def program(arch):
    return EXAM.replace(".exe", ARCHS[arch] + ".exe")


def offered(api):
    """Si la capa no trae DX12, respondería el de Wine y se le achacaría a ella."""
    return [p for p in PROBES if not p.endswith("12") or "d3d12" in api]


def steady(read, wait):
    """Espera a que el consumo se quede quieto → (todas las lecturas, si se quedó quieto); la última es la buena."""
    seen, begun = [read()], time.monotonic()
    while time.monotonic() - begun < STEADY_MAX_S and not wait(READ_EVERY_S):
        seen.append(read())
        last = seen[-STEADY_READS:]
        if None in last or len(last) == STEADY_READS and max(last) - min(last) <= STEADY_MB:
            return seen, True
    return seen, False


def follow(read, wait, read_at, enough=None):
    """Lee en los segundos pedidos; con `enough`, sigue hasta bajar de ahí o dejar de bajar → (MB, segundos)"""
    seen, at, begun = [], [], time.monotonic()

    def look(second):
        wait(max(0, second - (time.monotonic() - begun)))
        seen.append(read())
        at.append(second)

    for second in read_at:
        look(second)
    while enough is not None and None not in seen and seen[-1] > enough and at[-1] < SLOW_MAX_S:
        last = seen[-SLOW_READS:]
        if len(seen) >= len(read_at) + SLOW_READS and max(last) - min(last) <= STEADY_MB or wait(0):
            break
        look(at[-1] + SLOW_EVERY_S)
    return seen, at


def enough(probe, size_mb, steps):
    """MB por debajo de los que ya devolvió todo; None si faltó alguna lectura"""
    empty, filled = (steps.get(s, {}).get("mb", [None])[-1] for s in ("empty", "filled"))
    if empty is None or probe in LIGHT_MB and filled is None:
        return None
    return empty + KEPT * (max(0, filled - empty) if probe in LIGHT_MB else size_mb)


def wrote(pids):
    """MB que escribieron en el disco; None si no se pudo leer"""
    try:
        return max((u.written >> 20 for u in map(macos.details, pids) if u), default=None)
    except macos.Unreadable:
        return None


def forget(name, caches=None):
    """Borra lo que la capa guardó en el disco para ese programa: el nombre es único, así que nadie volverá a usarlo."""
    if not caches and sys.platform != "darwin":
        # esa carpeta solo existe en un Mac; fuera, solo los tests llegan aquí
        return
    # 65538 es _CS_DARWIN_USER_CACHE_DIR, que Python no conoce por su nombre
    for folder in glob.glob(os.path.join(glob.escape(caches or os.confstr(65538)), "*", glob.escape(name))):
        shutil.rmtree(folder, ignore_errors=True)


def wait_turn(stop):
    """Espera a que nadie esté abriendo → si le llegó el turno; False si se interrumpió antes."""
    while not stop.is_set():
        if OPENING.acquire(timeout=0.05):
            return True
    return False


def run_once(profile, root, exam, probe, size_mb, seed, timeout, stop, read_at=READ_AT_S, seen=None):
    """→ ({paso: mensaje con `mb`}, motivo si no terminó); `seen` recibe cada lectura buena y los pasos de ese momento"""
    with tempfile.TemporaryDirectory() as tmp:
        # un nombre único: así se mide y se cierra solo este proceso
        name = f"memgov_{os.path.basename(tmp)}.exe"
        exe, out = os.path.join(tmp, name), os.path.join(tmp, "out.jsonl")
        shutil.copy(exam, exe)
        command = profile.command(root, exe) + [probe, "Z:" + tmp.replace("/", "\\"), str(size_mb), str(seed)]
        pids = lambda: macos.pids_running(name, {os.getpid()})
        steps, turns, found = {}, 0, []
        gone, reloading = None, []

        def read():
            try:
                sizes = [u[0] for u in map(macos.usage, found) if u]
            except macos.Unreadable:
                return None
            if sizes and seen:
                seen(max(sizes), steps)
            return max(sizes) if sizes else None

        if not wait_turn(stop):
            return steps, INTERRUPTED
        opening, begun = True, time.monotonic()
        moved = begun

        def opened():
            nonlocal opening
            if opening:
                opening = False
                OPENING.release()

        try:
            game = subprocess.Popen(command, env={**os.environ, **profile.environment(root)}, cwd=tmp, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except BaseException:
            opened()
            raise
        try:
            while True:
                if stop.is_set():
                    return steps, INTERRUPTED
                lines = []
                if os.path.exists(out):
                    with open(out, encoding="utf-8", errors="replace") as f:
                        lines = f.read().split("\n")[:-1]
                if lines or time.monotonic() - begun > OPENING_MAX_S:
                    opened()
                if probe.startswith("reload") and "empty" in steps and "filled" not in steps or probe.startswith("shaders") and "start" in steps:
                    reloading.append(read())
                elif seen and found:
                    read()
                if len(lines) <= len(steps):
                    # desde el último paso: una capa lenta que avanza no está atascada
                    if time.monotonic() - moved > timeout:
                        return steps, t("it was cut off after {s} s without progress", s=timeout)
                    if game.poll() is None or pids():
                        gone = None
                    else:
                        gone = gone or time.monotonic()
                        if time.monotonic() - gone > GONE_S:
                            return steps, t("the probe closed by itself")
                    stop.wait(0.05)
                    continue
                try:
                    message = json.loads(lines[len(steps)])
                    step = check(message, probe)
                except (ValueError, MessageError) as e:
                    return steps, t("invalid message: {why}", why=cause(e))
                if step in steps:
                    return steps, t("repeated message: {step}", step=step)
                steps[step] = message
                if step in ("done", "error"):
                    return steps, None
                if step in ("empty", "plain", "filled", "released", "rewritten", *LAPS):
                    found, destroys = pids(), probe in LETS_GO
                    if step == "released":
                        message["mb"], message["at_s"] = follow(read, stop.wait, read_at, enough(probe, size_mb, steps) if destroys else None)
                    elif step == "filled" and destroys:
                        # sin esperar: los restos de las rondas anteriores también son parte de lo que se mide
                        message["mb"] = [read()]
                    elif step == "filled" and probe.startswith("reload"):
                        message["mb"] = [read()]
                        message["peak_mb"] = max((mb for mb in reloading + message["mb"] if mb is not None), default=None)
                    else:
                        if step in LAPS:
                            # lo escrito en el disco y el máximo con todos vivos: van al informe, no deciden
                            message["written_mb"] = wrote(found)
                            if probe.startswith("shaders"):
                                message["peak_mb"], reloading = max((mb for mb in reloading if mb is not None), default=None), []
                        message["mb"], quiet = steady(read, stop.wait)
                        if not quiet:
                            message["restless"] = True
                    turns += 1
                    with open(os.path.join(tmp, f"go{turns}"), "w"):
                        pass
                # al final, porque medir no gasta el plazo: es tiempo del examen, no de la capa
                moved = time.monotonic()
        except macos.Unreadable as e:
            # un fallo del Mac al medir no dice nada de la capa
            return steps, cause(e)
        finally:
            opened()
            if "done" in steps:
                try:
                    # el lanzador de CrossOver tarda unos 8 s en irse después de la prueba
                    game.wait(15)
                except subprocess.TimeoutExpired:
                    pass
            end_launcher(game)
            close(pids)
            forget(name)


@contextlib.contextmanager
def memory_pressure(enabled, ram_mb, cap_mb=2048):
    """Aplica presión de memoria acotada (nunca más de 1/4 de la RAM ni de cap_mb) y la suelta al terminar."""
    if not enabled:
        yield 0
        return
    mb = max(64, min(ram_mb // 4, cap_mb))
    balloon = bytearray(mb << 20)
    # tocar una posición por página de 4 KB para que macOS reserve la memoria de verdad
    balloon[::4096] = bytes((len(balloon) + 4095) // 4096)
    try:
        yield mb
    finally:
        balloon.clear()


@contextlib.contextmanager
def track_pressure(enabled, initial, read_pressure=None, interval=0.5):
    """Observa el nivel real de presión de memoria de macOS mientras dura una corrida con --under-pressure."""
    state = {"before": initial, "peak": initial}
    if not enabled:
        yield state
        return
    reader = read_pressure or macos.pressure

    def read_level(fallback):
        try:
            return reader()
        except macos.Unreadable:
            return fallback

    state["before"] = read_level(initial)
    state["peak"] = max(state["peak"], state["before"])
    stop_poll = threading.Event()

    def poll():
        while not stop_poll.wait(interval):
            level = read_level(state["peak"])
            if level > state["peak"]:
                state["peak"] = level

    worker = threading.Thread(target=poll, daemon=True)
    worker.start()
    try:
        yield state
    finally:
        stop_poll.set()
        worker.join(timeout=1.0)
        level = read_level(state["peak"])
        if level > state["peak"]:
            state["peak"] = level


def exam(profile, root, exe, probes, runs, size_mb, seed, timeout, stop, ram_mb, say=lambda *_: None, stop_early=False, hub=None):
    """→ {prueba: veredicto, motivo, quién responde y cada repetición}"""
    seen_lock, seen_votes = threading.Lock(), {p: set() for p in probes}
    started = time.monotonic()

    def one(job):
        probe, n = job
        if stop.is_set():
            return probe, (UNKNOWN, INTERRUPTED), {}, False
        if stop_early:
            with seen_lock:
                if len(seen_votes[probe]) > 1:
                    return probe, None, {}, True
        seen_cb = (lambda mb, _steps, _p=probe: hub.publish("sample", {"at_s": round(time.monotonic() - started, 2), "mb": mb, "wired_mb": 0, "label": _p})) if hub else None
        try:
            steps, why = run_once(profile, root, exe, probe, size_mb, seed + n, timeout, stop,
                                  **({"seen": seen_cb} if seen_cb else {}))
        except OSError as e:
            # por ejemplo, el disco lleno: se pierde esta repetición y no las que ya salieron
            steps, why = {}, cause(e)
        result = (UNKNOWN, why) if why else judge(probe, size_mb, steps, ram_mb)
        with seen_lock:
            seen_votes[probe].add(result[0])
        say(f"  {probe} {n + 1}/{runs}: {show(result[0])} · {show(result[1])}")
        return probe, result, steps, False

    out = {p: {"answers": PROBES[p], "runs": []} for p in probes}
    # por turnos: si el Mac cambia a mitad, afecta igual a todas las pruebas
    with ThreadPoolExecutor(AT_ONCE) as pool:
        for probe, result, steps, skipped in pool.map(one, [(p, n) for n in range(runs) for p in probes]):
            if skipped:
                continue
            out[probe]["runs"].append({"verdict": result[0], "reason": result[1], "steps": {
                k: {f: v for f, v in m.items() if f not in ("v", "probe", "step")} for k, m in steps.items()}})
    for p in out.values():
        p["verdict"], p["reason"] = together([(r["verdict"], r["reason"]) for r in p["runs"]])
    return out


def wine_reported(probes):
    """La versión que dice Wine, no la ficha; None si no se supo o si no fue siempre la misma."""
    said = {r["steps"]["done"]["wine"] for p in probes.values() for r in p["runs"] if "done" in r["steps"]}
    return said.pop() if len(said) == 1 else None


def table(r):
    lines = [f"{r['layer']} · " + {"i386": "32 bits · ", "aarch64": "ARM64 · "}.get(r["arch"], "") + f"{r['graphics_version']} · Wine: {r['wine_version']}"
             + (" (" + tr("it answers {version}", version=r["wine_reported"]) + ")" if r["wine_reported"] else "")
             + (" · " + tr("only a hint, fewer than 3 repetitions") if r["runs"] < 3 else "")]
    if r.get("under_pressure"):
        mb, before, peak = r.get("pressure_mb", 0), r.get("pressure_before", 1), r.get("pressure_peak", 1)
        if peak <= 1:
            lines.append("  " + tr("warning: --under-pressure held {mb} MB, but macOS memory pressure stayed normal ({before} → {peak}); reserves may not have been triggered", mb=mb, before=before, peak=peak))
        else:
            lines.append("  " + tr("under pressure: held {mb} MB, macOS memory pressure {before} → {peak}", mb=mb, before=before, peak=peak))
    for name, p in r["probes"].items():
        disk = ""
        if name.startswith("shaders") and p.get("runs"):
            wrote_mb = [run.get("steps", {}).get("lap3", {}).get("written_mb") for run in p["runs"]]
            wrote_mb = [mb for mb in wrote_mb if isinstance(mb, int)]
            if wrote_mb:
                disk = " (" + tr("wrote {mb} MB to disk", mb=max(wrote_mb)) + ")"
        lines += [f"  {show(PLAIN[name])}", f"      {show(p['verdict']).upper()} ({tr('answered by: {part}', part=show(p['answers']))}): {show(p['reason'])}{disk}"]
        if p["verdict"] != OK:
            lines.append("      " + tr("repeat: {command}", command=p["repeat"]))
    return "\n".join(lines)


def show_changes(rows, notes):
    said = lambda verdict: show(verdict or t("not tested"))
    for name, before, after in rows:
        print(f"  {'=' if before == after else tr('CHANGES')} {name}: {said(before)} → {said(after)}")
    for n in notes:
        print("  " + tr("warning: {note}", note=n))


def compare(paths, p, allow_diff=False):
    try:
        reports = []
        for path in paths:
            with open(path, encoding="utf-8") as f:
                reports.append(json.load(f))
        rows, notes = diff(*reports, allow_diff=allow_diff)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, NotComparable) as e:
        p.error(show(e))
    show_changes(rows, notes)
    return 0


def only(report, probes):
    return {**report, "probes": {n: r for n, r in report["probes"].items() if n in probes}}


def load_baseline(path, header, probes, allow_diff=False):
    """Se comprueba antes de medir: enterarse al final de que no era comparable costaría varios minutos."""
    with open(path, encoding="utf-8") as f:
        base = json.load(f)
    rows, _ = diff(base, {**header, "probes": {}}, allow_diff=allow_diff)
    gate(rows)
    if base["layer"] != header["layer"]:
        raise NotComparable(t("the baseline is of another layer ({layer}); to compare two layers use --compare", layer=base["layer"]))
    base = only(base, probes)
    if not base["probes"]:
        raise NotComparable(t("the baseline has none of these probes"))
    return base


def main(argv=None):
    try:
        return examine(argv)
    except Exception:
        traceback.print_exc()
        return CRASHED


def examine(argv):
    p = argparse.ArgumentParser(prog="memgov.exam", description=tr(
        "Examines a layer: does it give back the memory a game releases, and does it tell the truth about its content?"))
    p.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"), help=tr("compares two reports instead of examining"))
    p.add_argument("--target", help=tr("card of the layer (layers/*.json)"))
    p.add_argument("--root", help=tr("folder where it is installed"))
    p.add_argument("--probe", action="append", choices=list(PROBES), help=tr("only this probe; it can be repeated"))
    p.add_argument("--mode", choices=list(MODES), help=tr("preset of probes and repetitions: deterministic, quick, daily or precise"))
    p.add_argument("--group", action="append", choices=sorted(set(GROUPS.values())), help=tr("only probes in this area; it can be repeated"))
    p.add_argument("--dx", choices=("11", "12"), help=tr("only DirectX 11 or DirectX 12 probes"))
    p.add_argument("--arch", choices=list(ARCHS), default="x86_64", help=tr("kind of program: i386 examines the 32-bit part of the layer, and aarch64 the ARM64 one"))
    p.add_argument("--runs", type=int, help=tr("1 to 50"))
    p.add_argument("--size-mb", type=int, default=256, help=tr("16 to 512, in steps of 16"))
    p.add_argument("--timeout", type=int, default=60,
                   help=tr("seconds the layer may go without progress, 5 to 600"))
    p.add_argument("--seed", type=int, help=tr("to repeat the same content"))
    p.add_argument("--out", default="results/exam", help=tr("folder of the report"))
    p.add_argument("--baseline", metavar="REPORT",
                   help=tr("earlier report of this same Mac: it fails only if something got worse since"))
    p.add_argument("--allow-diff", action="store_true",
                   help=tr("compare even if the version of memgov, macOS or Wine differs, showing a warning"))
    p.add_argument("--under-pressure", action="store_true",
                   help=tr("hold bounded RAM pressure in the background to test whether the layer releases reserves"))
    p.add_argument("--live", action="store_true",
                   help=tr("start the local web dashboard and stream readings in real time"))
    a = p.parse_args(argv)
    if a.compare:
        return compare(a.compare, p, allow_diff=a.allow_diff)
    if not a.target or not a.root:
        p.error(tr("--target and --root are needed"))
    runs = a.runs if a.runs is not None else (MODES[a.mode][0] if a.mode else 3)
    stop_early = bool(a.mode and MODES[a.mode][2]) and a.runs is None
    for ok, why in ((1 <= runs <= 50, t("{option} goes from {low} to {high}", option="--runs", low=1, high=50)),
                    (5 <= a.timeout <= 600, t("{option} goes from {low} to {high}", option="--timeout", low=5, high=600)),
                    (16 <= a.size_mb <= 512 and a.size_mb % 16 == 0, t("--size-mb goes from 16 to 512, in steps of 16")),
                    (a.seed is None or 0 <= a.seed < 1 << 31, t("{option} goes from {low} to {high}", option="--seed", low=0, high=2147483647)),
                    (os.path.isfile(program(a.arch)), t("build/{name} is missing: use the zip of a release, which brings it, or compile it with make", name=os.path.basename(program(a.arch))))):
        if not ok:
            p.error(show(why))
    try:
        profile = read(a.target)
    except (OSError, ProfileError) as e:
        p.error(show(e))
    root, seed = os.path.abspath(a.root), random.randrange(1 << 31) if a.seed is None else a.seed
    command = profile.command(root, "x")[0]
    if not os.access(command, os.X_OK):
        p.error(tr("cannot run {path}", path=command))
    stop = threading.Event()
    on_stop(lambda *_: stop.set())
    able = offered(profile.api)
    if a.arch not in profile.arch:
        p.error(tr("the card does not say that layer runs {arch} programs", arch=a.arch))
    if a.probe and not set(a.probe) <= set(able):
        p.error(tr("the card says that layer has no DX12"))
    probes = select_probes(able, a.probe, a.mode, a.group, a.dx)
    if not probes:
        p.error(tr("no probe matches those filters"))
    try:
        mac = macos.machine()
    except macos.Unreadable as e:
        p.error(show(e))
    under_pressure = a.under_pressure or a.mode == "stress"
    header = {"v": FORMAT, "memgov": VERSION, "mac": mac, "layer": profile.id, "arch": a.arch, "graphics_version": profile.graphics_version,
              "wine_version": profile.wine_version, "wine_reported": None, "size_mb": a.size_mb, "runs": runs, "seed": seed, "interrupted": False}
    base = None
    if a.baseline:
        try:
            base = load_baseline(a.baseline, header, probes, allow_diff=a.allow_diff)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, NotComparable) as e:
            p.error(f"--baseline: {show(e)}")
    try:
        writable(a.out)
    except OSError as e:
        p.error(f"--out: {show(e)}")
    print(f"{profile.id}: " + tr("{n} probes × {runs}, seed {seed}", n=len(probes), runs=runs, seed=seed), flush=True)
    ours = os.path.join(os.path.dirname(os.path.dirname(EXAM)), "layers", os.path.basename(a.target))
    card = f"layers/{os.path.basename(a.target)}" if os.path.realpath(a.target) == os.path.realpath(ours) else "<card>"
    arch = "" if a.arch == "x86_64" else f"--arch {a.arch} "
    try:
        with measurement_lock(), live.live_session(a.live, a.out) as hub:
            with memory_pressure(under_pressure, mac["ram_mb"]) as pressure_mb, \
                 track_pressure(under_pressure, mac["pressure"]) as pressure_state, \
                 temporary_prefix(root, dict(os.environ)) as run_env:
                old_prefix = os.environ.get("WINEPREFIX")
                if "WINEPREFIX" in run_env and run_env["WINEPREFIX"] != old_prefix:
                    os.environ["WINEPREFIX"] = run_env["WINEPREFIX"]
                try:
                    results = exam(profile, root, program(a.arch), probes, runs, a.size_mb, seed, a.timeout, stop, mac["ram_mb"],
                                   lambda text: print(text, flush=True), stop_early=stop_early, hub=hub)
                finally:
                    if old_prefix is None:
                        os.environ.pop("WINEPREFIX", None)
                    else:
                        os.environ["WINEPREFIX"] = old_prefix
            for name, r in results.items():
                r["repeat"] = (f"python3 -m memgov.exam --target {card} --root <installation> "
                               f"{arch}--probe {name} --runs {runs} --size-mb {a.size_mb} --timeout {a.timeout} --seed {seed}")
            pressure_info = ({"under_pressure": True, "pressure_mb": pressure_mb,
                              "pressure_before": pressure_state["before"], "pressure_peak": pressure_state["peak"]}
                             if under_pressure else {})
            report = {**header, **pressure_info, "wine_reported": wine_reported(results), "interrupted": stop.is_set(), "probes": results}
            path = save(a.out, profile.id, report)
            print(table(report) + "\n  " + tr("report: {path}", path=path))
            if hub is not None:
                rel = os.path.relpath(path, os.path.abspath(a.out)).replace(os.sep, "/")
                hub.finish(a.out, rel)
    except (OSError, subprocess.SubprocessError) as e:
        p.error(show(e))
    if base is None:
        return exit_code([r["verdict"] for r in results.values()])
    try:
        rows, notes = diff(base, report, allow_diff=a.allow_diff)
    except NotComparable as e:
        p.error(f"--baseline: {show(e)}")
    code, worse, unclear = gate(rows)
    print(tr("against the baseline:"))
    show_changes(rows, notes)
    print("  " + (tr("WORSE: {probes}", probes=", ".join(worse)) if worse else
                  tr("inconclusive: {probes}", probes=", ".join(unclear)) if unclear else tr("nothing got worse")))
    return code


if __name__ == "__main__":
    sys.exit(main())
