"""Examina una capa: ¿devuelve la memoria que un juego suelta y dice la verdad sobre su contenido?"""
import argparse
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import FORMAT, VERSION, macos
from .observe import close, end_launcher, save
from .profile import ProfileError, load
from .text import cause, show, t, tr
from .verdict import (KEPT, OK, PROBES, UNKNOWN, MessageError, NotComparable, check, diff, exit_code, gate, judge, together)

EXAM = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", "exam.exe")
ARCHS = ("x86_64", "i386")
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
INTERRUPTED = t("it was interrupted")
PLAIN = {"mem_reset": t("Ordinary memory the game no longer needs"), "offer_texture": t("Textures the game lends (DX11)"),
         "offer_buffer": t("Data the game lends (DX11)"), "destroy11": t("Destroyed textures (DX11)"),
         "destroy12": t("Destroyed textures (DX12)"),
         "reload11": t("Change of level: release and load in a row (DX11)"),
         "reload12": t("Change of level: release and load in a row (DX12)"),
         "evict12": t("Textures the game sets aside (DX12)"),
         "budget": t("How much memory it tells the game there is")}


def program(arch):
    return EXAM if arch == "x86_64" else EXAM.replace(".exe", "32.exe")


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


def wait_turn(stop):
    """Espera a que nadie esté abriendo → si le llegó el turno; False si se interrumpió antes."""
    while not stop.is_set():
        if OPENING.acquire(timeout=0.05):
            return True
    return False


def run_once(profile, root, exam, probe, size_mb, seed, timeout, stop, read_at=READ_AT_S):
    """→ ({paso: mensaje con `mb`}, motivo si no terminó)"""
    with tempfile.TemporaryDirectory() as tmp:
        # un nombre único: así se mide y se cierra solo este proceso
        name = f"memgov_{os.path.basename(tmp)}.exe"
        exe, out = os.path.join(tmp, name), os.path.join(tmp, "out.jsonl")
        shutil.copy(exam, exe)
        command = profile.command(root, exe) + [probe, "Z:" + tmp.replace("/", "\\"), str(size_mb), str(seed)]
        pids = lambda: macos.pids_running(name, {os.getpid()})
        steps, turns, found = {}, 0, []
        measuring, gone, reloading = 0, None, []

        def read():
            try:
                sizes = [u[0] for u in map(macos.usage, found) if u]
            except macos.Unreadable:
                return None
            return max(sizes) if sizes else None

        if not wait_turn(stop):
            return steps, INTERRUPTED
        opening, begun = True, time.monotonic()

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
                if probe.startswith("reload") and "empty" in steps and "filled" not in steps:
                    reloading.append(read())
                if len(lines) <= len(steps):
                    # medir no gasta el plazo: es tiempo del examen, no de la capa
                    if time.monotonic() - begun - measuring > timeout:
                        return steps, t("it was cut off after {s} s", s=timeout)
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
                if step in ("empty", "filled", "released"):
                    started, found, destroys = time.monotonic(), pids(), probe.startswith("destroy")
                    if step == "released":
                        base = steps["empty"]["mb"][-1] if destroys and "empty" in steps else None
                        message["mb"], message["at_s"] = follow(read, stop.wait, read_at, None if base is None else base + KEPT * size_mb)
                    elif step == "filled" and destroys:
                        # sin esperar: los restos de las rondas anteriores también son parte de lo que se mide
                        message["mb"] = [read()]
                    elif step == "filled" and probe.startswith("reload"):
                        message["mb"] = [read()]
                        message["peak_mb"] = max((mb for mb in reloading + message["mb"] if mb is not None), default=None)
                    else:
                        message["mb"], quiet = steady(read, stop.wait)
                        if not quiet:
                            message["restless"] = True
                    measuring += time.monotonic() - started
                    turns += 1
                    with open(os.path.join(tmp, f"go{turns}"), "w"):
                        pass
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


def exam(profile, root, exe, probes, runs, size_mb, seed, timeout, stop, ram_mb, say=lambda *_: None):
    """→ {prueba: veredicto, motivo, quién responde y cada repetición}"""
    def one(job):
        probe, n = job
        if stop.is_set():
            return probe, (UNKNOWN, INTERRUPTED), {}
        steps, why = run_once(profile, root, exe, probe, size_mb, seed + n, timeout, stop)
        result = (UNKNOWN, why) if why else judge(probe, size_mb, steps, ram_mb)
        say(f"  {probe} {n + 1}/{runs}: {show(result[0])} · {show(result[1])}")
        return probe, result, steps

    out = {p: {"answers": PROBES[p], "runs": []} for p in probes}
    # por turnos: si el Mac cambia a mitad, afecta igual a todas las pruebas
    with ThreadPoolExecutor(AT_ONCE) as pool:
        for probe, result, steps in pool.map(one, [(p, n) for n in range(runs) for p in probes]):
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
    lines = [f"{r['layer']} · " + ("32 bits · " if r["arch"] == "i386" else "") + f"{r['graphics_version']} · Wine: {r['wine_version']}"
             + (" (" + tr("it answers {version}", version=r["wine_reported"]) + ")" if r["wine_reported"] else "")
             + (" · " + tr("only a hint, fewer than 3 repetitions") if r["runs"] < 3 else "")]
    for name, p in r["probes"].items():
        lines += [f"  {show(PLAIN[name])}", f"      {show(p['verdict']).upper()} ({tr('answered by: {part}', part=show(p['answers']))}): {show(p['reason'])}"]
        if p["verdict"] != OK:
            lines.append("      " + tr("repeat: {command}", command=p["repeat"]))
    return "\n".join(lines)


def show_changes(rows, notes):
    said = lambda verdict: show(verdict or t("not tested"))
    for name, before, after in rows:
        print(f"  {'=' if before == after else tr('CHANGES')} {name}: {said(before)} → {said(after)}")
    for n in notes:
        print("  " + tr("warning: {note}", note=n))


def compare(paths, p):
    try:
        reports = []
        for path in paths:
            with open(path, encoding="utf-8") as f:
                reports.append(json.load(f))
        rows, notes = diff(*reports)
    except (OSError, ValueError, KeyError, TypeError, NotComparable) as e:
        p.error(show(e))
    show_changes(rows, notes)
    return 0


def only(report, probes):
    return {**report, "probes": {n: r for n, r in report["probes"].items() if n in probes}}


def load_baseline(path, header, probes):
    """Se comprueba antes de medir: enterarse al final de que no era comparable costaría varios minutos."""
    with open(path, encoding="utf-8") as f:
        base = json.load(f)
    rows, _ = diff(base, {**header, "probes": {}})
    gate(rows)
    if base["layer"] != header["layer"]:
        raise NotComparable(t("the baseline is of another layer ({layer}); to compare two layers use --compare", layer=base["layer"]))
    base = only(base, probes)
    if not base["probes"]:
        raise NotComparable(t("the baseline has none of these probes"))
    return base


def main(argv=None):
    p = argparse.ArgumentParser(prog="memgov.exam", description=tr(
        "Examines a layer: does it give back the memory a game releases, and does it tell the truth about its content?"))
    p.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"), help=tr("compares two reports instead of examining"))
    p.add_argument("--target", help=tr("card of the layer (layers/*.json)"))
    p.add_argument("--root", help=tr("folder where it is installed"))
    p.add_argument("--probe", action="append", choices=list(PROBES), help=tr("only this probe; it can be repeated"))
    p.add_argument("--arch", choices=ARCHS, default=ARCHS[0], help=tr("kind of program: i386 examines the 32-bit part of the layer"))
    p.add_argument("--runs", type=int, default=5, help=tr("1 to 50"))
    p.add_argument("--size-mb", type=int, default=256, help=tr("16 to 512, in steps of 16"))
    p.add_argument("--timeout", type=int, default=60,
                   help=tr("seconds the layer may take in each repetition, 5 to 600"))
    p.add_argument("--seed", type=int, help=tr("to repeat the same content"))
    p.add_argument("--out", default="results/exam", help=tr("folder of the report"))
    p.add_argument("--baseline", metavar="REPORT",
                   help=tr("earlier report of this same Mac: it fails only if something got worse since"))
    a = p.parse_args(argv)
    if a.compare:
        return compare(a.compare, p)
    if not a.target or not a.root:
        p.error(tr("--target and --root are needed"))
    for ok, why in ((1 <= a.runs <= 50, t("{option} goes from {low} to {high}", option="--runs", low=1, high=50)),
                    (5 <= a.timeout <= 600, t("{option} goes from {low} to {high}", option="--timeout", low=5, high=600)),
                    (16 <= a.size_mb <= 512 and a.size_mb % 16 == 0, t("--size-mb goes from 16 to 512, in steps of 16")),
                    (a.seed is None or 0 <= a.seed < 1 << 31, t("{option} goes from {low} to {high}", option="--seed", low=0, high=2147483647)),
                    (os.path.isfile(program(a.arch)), t("build/{name} is missing: use the zip of a release, which brings it, or compile it with make", name=os.path.basename(program(a.arch))))):
        if not ok:
            p.error(show(why))
    try:
        with open(a.target, encoding="utf-8") as f:
            profile = load(f.read())
    except (OSError, ProfileError) as e:
        p.error(show(e))
    root, seed = os.path.abspath(a.root), random.randrange(1 << 31) if a.seed is None else a.seed
    command = profile.command(root, "x")[0]
    if not os.access(command, os.X_OK):
        p.error(tr("cannot run {path}", path=command))
    stop = threading.Event()
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: stop.set())
    able = offered(profile.api)
    if a.arch not in profile.arch:
        p.error(tr("the card does not say that layer runs {arch} programs", arch=a.arch))
    probes = [n for n in PROBES if n in (a.probe or able)]
    if not set(probes) <= set(able):
        p.error(tr("the card says that layer has no DX12"))
    try:
        mac = macos.machine()
    except macos.Unreadable as e:
        p.error(show(e))
    header = {"v": FORMAT, "memgov": VERSION, "mac": mac, "layer": profile.id, "arch": a.arch, "graphics_version": profile.graphics_version,
              "wine_version": profile.wine_version, "wine_reported": None, "size_mb": a.size_mb, "runs": a.runs, "seed": seed, "interrupted": False}
    base = None
    if a.baseline:
        try:
            base = load_baseline(a.baseline, header, probes)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, NotComparable) as e:
            p.error(f"--baseline: {show(e)}")
    print(f"{profile.id}: " + tr("{n} probes × {runs}, seed {seed}", n=len(probes), runs=a.runs, seed=seed), flush=True)
    results = exam(profile, root, program(a.arch), probes, a.runs, a.size_mb, seed, a.timeout, stop, mac["ram_mb"],
                   lambda text: print(text, flush=True))
    ours = os.path.join(os.path.dirname(os.path.dirname(EXAM)), "layers", os.path.basename(a.target))
    card = f"layers/{os.path.basename(a.target)}" if os.path.realpath(a.target) == os.path.realpath(ours) else "<card>"
    for name, r in results.items():
        r["repeat"] = (f"python3 -m memgov.exam --target {card} --root <installation> "
                       f"{'' if a.arch == ARCHS[0] else f'--arch {a.arch} '}--probe {name} --runs {a.runs} --size-mb {a.size_mb} --timeout {a.timeout} --seed {seed}")
    report = {**header, "wine_reported": wine_reported(results), "interrupted": stop.is_set(), "probes": results}
    os.makedirs(a.out, exist_ok=True)
    path = save(a.out, profile.id, report)
    print(table(report) + "\n  " + tr("report: {path}", path=path))
    if base is None:
        return exit_code([r["verdict"] for r in results.values()])
    try:
        rows, notes = diff(base, report)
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
