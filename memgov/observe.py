"""Lanza un juego con el wrapper al lado y dice si sus tirones coinciden con lecturas del swap."""
import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from statistics import median

from . import FORMAT, macos
from .judge import APART, COINCIDES, UNSURE, Sample, judge
from .profile import ProfileError, load
from .text import cause, show, t, tr
from .trace import NotMeasured, TraceError, parse

PERIOD_S = 0.05
APPEAR_S = 240
WRAPPER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", "dxgi.dll")


# lo que se pone junto al juego mientras se mide
PLACED = ("dxgi.dll", "memgov.ini")
# texto que solo lleva nuestra dxgi.dll, en cualquier versión: la de DXVK o la del propio juego no se confunden con ella
SIGNATURE = b"memgov wrapper: "


def is_32bit(exe):
    """Lo dice la cabecera del .exe; si no se entiende, se trata como de 64.

    Uno de .NET puede llevar cabecera de 32 y correr en 64: solo cuenta si exige 32 en sus propias opciones.
    """
    with open(exe, "rb") as f:
        def number(at, size=4):
            f.seek(at)
            return int.from_bytes(f.read(size), "little")

        pe = number(60)
        if number(0, 2) != 0x5A4D or number(pe) != 0x4550 or number(pe + 4, 2) != 0x14C:
            return False
        options, dotnet = pe + 24, 0
        if number(options + 92) > 14:
            dotnet = number(options + 208)
        if not dotnet:
            return True
        for n in range(number(pe + 6, 2)):
            section = options + number(pe + 20, 2) + 40 * n
            start = number(section + 12)
            if start <= dotnet < start + number(section + 16):
                return bool(number(number(section + 20) + dotnet - start + 16) & 2)
        return False


def left_behind(folder):
    """Lo de memgov que quedó en la carpeta de un juego porque lo mataron antes de limpiar. → rutas"""
    found = []
    for name, mark in zip(PLACED, (SIGNATURE, b"[memgov]")):
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            with open(path, "rb") as f:
                if mark in f.read():
                    found.append(path)
    return found


class Usage:
    """Suma lo leído del disco por los procesos del juego, sin saltos cuando aparece o se cierra uno."""

    def __init__(self):
        self.last, self.read = {}, 0

    def update(self, pids):
        """→ (MB del mayor, bytes leídos); None si no se vio ninguno o si alguno no se dejó leer"""
        now, unread = {}, {}
        for pid in pids:
            try:
                u = macos.usage(pid)
            except macos.Unreadable:
                # se guarda lo último que se supo: al volver a leerlo se cuenta también lo de en medio
                unread[pid] = self.last.get(pid)
                continue
            if u:
                now[pid] = u
        self.read += sum(u[1] - self.last[pid] for pid, u in now.items() if pid in self.last)
        self.last = {**{pid: read for pid, read in unread.items() if read is not None}, **{pid: u[1] for pid, u in now.items()}}
        return max((u[0] for u in now.values()), default=0), self.read if now and not unread else None


def sample(usage, pids):
    size, read = usage.update(pids)
    return Sample(time.time() * 1000, read, macos.swap_pages_read(), macos.pressure(), size)


def follow(samples, usage, pids):
    """Añade una muestra; si macOS no contesta queda un hueco, y un tirón dentro de un hueco sale «sin concluir»."""
    try:
        samples.append(sample(usage, pids))
    except macos.Unreadable:
        pass


def close(pids):
    """Cierra el juego aunque el lanzador de la capa lo haya puesto en otro grupo de procesos, como hace CrossOver."""
    try:
        _close(pids)
    except macos.Unreadable as e:
        # un aviso y no un error: lo medido hasta aquí vale y no debe perderse
        print(tr("could not check that the game closed, look at it yourself: {why}", why=show(e)), file=sys.stderr)


def _close(pids):
    for sign in (signal.SIGTERM, signal.SIGKILL):
        for pid in pids():
            try:
                os.kill(pid, sign)
            except ProcessLookupError:
                pass
        until = time.monotonic() + 5
        while pids() and time.monotonic() < until:
            time.sleep(0.2)


def save(folder, layer, report):
    """→ ruta del informe; dos que terminan en el mismo segundo no se pisan ni se pierden"""
    name, n = time.strftime("%Y%m%d-%H%M%S") + f"-{layer}", 1
    while True:
        path = os.path.join(folder, name + (f"-{n}" if n > 1 else "") + ".json")
        try:
            with open(path, "x", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=1)
            return path
        except FileExistsError:
            n += 1


def end_launcher(game):
    for sign in (signal.SIGTERM, signal.SIGKILL):
        if game.poll() is not None:
            return
        try:
            os.killpg(game.pid, sign)
        except (ProcessLookupError, PermissionError):
            # macOS responde así si el lanzador acaba de cerrarse y nadie ha recogido aún su salida
            pass
        try:
            game.wait(10)
        except subprocess.TimeoutExpired:
            pass


def look(running, known):
    """Los procesos del juego ahora; si macOS no contesta, los que ya se conocían: el juego no se ha cerrado por eso."""
    try:
        return running()
    except macos.Unreadable:
        return known


def record_external(command, exe, timeout, stop):
    """Lo mismo que `record` con un juego que abre otro programa (Steam): se espera a que aparezca y se mide desde ahí."""
    name, usage = os.path.basename(exe), Usage()
    others = {os.getpid(), *macos.pids_running(name, set())}
    running = lambda: macos.pids_running(name, others)
    subprocess.run(command, shell=True, check=True, timeout=60)
    until, pids = time.monotonic() + APPEAR_S, []
    while not pids and not stop.is_set() and time.monotonic() < until:
        stop.wait(0.5)
        pids = look(running, pids)
    begun = looked = time.monotonic()
    samples, end = [], "timeout" if pids else "interrupted" if stop.is_set() else "not started"
    try:
        samples.append(sample(usage, pids))
        while pids and time.monotonic() - begun < timeout:
            if stop.is_set():
                end = "interrupted"
                break
            if time.monotonic() - looked > 1:
                pids, looked = look(running, pids), time.monotonic()
                if not pids:
                    end = "exit"
                    break
            follow(samples, usage, pids)
            stop.wait(PERIOD_S)
    finally:
        close(running)
    return samples, end, None


def record(command, env, exe, timeout, stop):
    """→ (muestras, motivo de fin, código de salida)"""
    pids, looked, usage = [], 0.0, Usage()
    # si ya había otra copia abierta, ni se mide ni se cierra
    others = {os.getpid(), *macos.pids_running(os.path.basename(exe), set())}
    samples = [sample(usage, pids)]
    name, begun = os.path.basename(exe), time.monotonic()
    # lo que escribe el juego va con los errores: la salida es solo el resultado
    game = subprocess.Popen(command, env=env, cwd=os.path.dirname(exe), stdin=subprocess.DEVNULL, stdout=2, start_new_session=True)
    end = "timeout"
    try:
        while time.monotonic() - begun < timeout:
            if stop.is_set():
                end = "interrupted"
                break
            if game.poll() is not None:
                end = "exit"
                break
            if time.monotonic() - looked > 1:
                pids, looked = look(lambda: macos.pids_running(name, others), pids), time.monotonic()
            follow(samples, usage, pids)
            stop.wait(PERIOD_S)
    finally:
        end_launcher(game)
        close(lambda: macos.pids_running(name, others))
    return samples, end, game.returncode


def curve(samples, every_ms=10_000):
    """MB al empezar cada tramo: permite comparar dos partidas en el mismo momento y no solo por su máximo."""
    out, due = [], samples[0].t_ms
    for s in samples:
        if s.t_ms >= due:
            out.append(s.footprint_mb)
            due += every_ms
    return out


def graphics(memory, live_peak, memory_at):
    """Lo que el juego creó y destruyó en la gráfica, en MB; None si no se pudo contar entero."""
    if memory is None or memory["untagged"]:
        return None
    return {"made": memory["made"], "made_mb": memory["made_bytes"] >> 20, "destroyed": memory["gone"], "destroyed_mb": memory["gone_bytes"] >> 20,
            "live_peak_mb": live_peak >> 20, "unknown_size": memory["unsized"], "offered": memory["offered"], "reclaimed": memory["reclaimed"],
            "evicted": memory["evicted"], "made_resident": memory["resident"],
            "made_destroyed_mb_at_s": [[at, made >> 20, gone >> 20] for at, made, gone in memory_at]}


def summarize(profile, exe, text, samples, end, code, timeout, limit_mb):
    out = {"v": FORMAT, "layer": profile.id, "graphics_version": profile.graphics_version,
           "wine_version": profile.wine_version, "game": os.path.basename(exe), "end": end, "exit_code": code,
           "timeout_s": timeout, "limit_mb": limit_mb, "lowered_answers": None,
           "peak_mb": max(s.footprint_mb for s in samples) or None,
           "mb_every_10s": curve(samples),
           "max_pressure": max(s.pressure for s in samples),
           "game_disk_mb": max((s.disk_bytes or 0) for s in samples) >> 20,
           "mac_swap_pages": samples[-1].swap_pages - samples[0].swap_pages}
    try:
        trace = parse(text)
    except NotMeasured as e:
        return {**out, "status": t("not measured"), "reason": cause(e)}
    except TraceError as e:
        return {**out, "status": t("error"), "reason": cause(e)}
    v = judge(trace.frames_ms, samples)
    gaps = [b - a for a, b in zip(trace.frames_ms, trace.frames_ms[1:])]
    first = trace.frames_ms[0] if trace.frames_ms else 0
    return {**out, "status": t("measured") if v.enough else UNSURE,
            **({} if v.enough else {"reason": t("too few frames")}),
            "frames": len(trace.frames_ms), "median_frame_ms": round(median(gaps), 2) if gaps else None,
            "budget_queries": trace.budget_queries, "lowered_answers": trace.lowered, "graphics": graphics(trace.memory, trace.live_peak, trace.memory_at),
            "clean_end": trace.clean_end, "swap_between_stutters": round(v.chance_step, 3),
            "stutters": [{"at_s": round((s.at_ms - first) / 1000, 2), "ms": round(s.length_ms, 1), "swap": s.label}
                         for s in v.stutters]}


ENDS = {"timeout": t("cut off by the time limit"), "interrupted": t("interrupted"), "not started": t("the game never opened")}


def table(r):
    lines = [f"{r['game']} · {r['layer']} · {show(r['status'])}" + (f": {show(r['reason'])}" if "reason" in r else "")
             + (f" · {show(ENDS[r['end']])}" if r["end"] in ENDS else "")]
    unknown = tr("not measured")
    if "frames" in r:
        labels = [s["swap"] for s in r["stutters"]]
        lines += ["  " + tr("frames: {n}   usual: {time}", n=r["frames"], time=f"{r['median_frame_ms']} ms" if r["median_frame_ms"] else unknown),
                  "  " + tr("stutters: {n}", n=len(labels)) + "   " + "   ".join(
                      f"{show(k)}: {labels.count(k)}" for k in (COINCIDES, APART, UNSURE)),
                  "  " + tr("times it asked for the limit: {n}", n=unknown if r["budget_queries"] is None else r["budget_queries"])]
        g = r["graphics"]
        if g is None:
            lines.append("  " + tr("graphics memory of the game: not measured"))
        else:
            lines += ["  " + tr("graphics memory of the game: created {made_mb} MB in {made} pieces, destroyed {destroyed_mb} MB in {destroyed}; "
                                "at once, {live_peak_mb} MB at most", **{k: g[k] for k in ("made_mb", "made", "destroyed_mb", "destroyed", "live_peak_mb")})
                      + ("; " + tr("{n} of unknown size", n=g["unknown_size"]) if g["unknown_size"] else ""),
                      "  " + tr("lent: {offered}   asked back: {reclaimed}   set aside: {evicted}   brought back: {made_resident}",
                                **{k: g[k] for k in ("offered", "reclaimed", "evicted", "made_resident")})]
        if r["limit_mb"]:
            lowered = r["lowered_answers"]
            lines.append("  " + (tr("simulated limit: {mb} MB, but the layer did not let it be applied", mb=r["limit_mb"]) if lowered is None else
                                 tr("simulated limit: {mb} MB, seen by the game {n} times", mb=r["limit_mb"], n=lowered)))
    lines += ["  " + tr("peak memory: {peak}   pages read back from swap (whole Mac): {pages}",
                       peak=f"{r['peak_mb']} MB" if r["peak_mb"] else unknown, pages=r["mac_swap_pages"]),
              "  " + tr("\"Coincides\" does not prove that swap is the cause.")]
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(prog="memgov.observe", description=tr("Opens a game with the wrapper next to it and says whether its stutters coincide with reads from swap."))
    p.add_argument("--target", required=True, help=tr("card of the layer (layers/*.json)"))
    p.add_argument("--root", help=tr("folder where it is installed; not needed with --launch"))
    p.add_argument("--launch",
                   help=tr("command that opens the game another way, such as Steam; memgov only waits and measures"))
    p.add_argument("--timeout", type=int, default=600, help=tr("5 to 7200 seconds"))
    p.add_argument("--limit-mb", type=int, help=tr("the game believes there is this much video memory: 256 to 65536"))
    p.add_argument("--out", default="results", help=tr("folder of the report"))
    p.add_argument("exe")
    p.add_argument("args", nargs=argparse.REMAINDER)
    a = p.parse_args(argv)
    exe = os.path.abspath(a.exe)
    if not 5 <= a.timeout <= 7200:
        p.error(tr("{option} goes from {low} to {high}", option="--timeout", low=5, high=7200))
    if a.limit_mb is not None and not 256 <= a.limit_mb <= 65536:
        p.error(tr("{option} goes from {low} to {high}", option="--limit-mb", low=256, high=65536))
    if not os.path.isfile(exe):
        p.error(tr("{path} does not exist", path=exe))
    # un juego de 32 bits no puede cargar una dll de 64
    wrapper = WRAPPER.replace(".dll", "32.dll") if is_32bit(exe) else WRAPPER
    if not os.path.isfile(wrapper):
        p.error(tr("{path} does not exist", path=wrapper))
    try:
        with open(a.target, encoding="utf-8") as f:
            profile = load(f.read())
    except (OSError, ProfileError) as e:
        p.error(show(e))
    if bool(a.root) == bool(a.launch):
        p.error(tr("one of --root and --launch is needed, not both"))
    if a.launch and a.args:
        p.error(tr("with --launch, the arguments of the game are set in the other program"))
    root = os.path.abspath(a.root) if a.root else ""
    if root:
        command = profile.command(root, exe) + a.args
        if not os.access(command[0], os.X_OK):
            p.error(tr("cannot run {path}", path=command[0]))
    try:
        macos.pressure()
    except macos.Unreadable as e:
        p.error(show(e))
    placed, settings = (os.path.join(os.path.dirname(exe), name) for name in PLACED)
    try:
        forgotten = left_behind(os.path.dirname(exe))
    except OSError as e:
        p.error(show(e))
    for path in (placed, settings):
        if path in forgotten:
            p.error(tr("{path} was left by a memgov that was killed: if none is measuring now, delete it", path=path))
        if os.path.lexists(path):
            p.error(tr("the game already has {name}; it is left alone", name=os.path.basename(path)))
    # un aviso y no una excepción: así la limpieza y el informe terminan aunque se interrumpa en cualquier paso
    stop = threading.Event()
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: stop.set())
    os.makedirs(a.out, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        trace = os.path.join(tmp, "trace.jsonl")
        overrides = os.environ.get("WINEDLLOVERRIDES", "")
        windows_trace = "Z:" + trace.replace("/", "\\")
        env = {**os.environ, **profile.environment(root), "MEMGOV_TRACE": windows_trace,
               "WINEDLLOVERRIDES": (overrides + ";" if overrides else "") + "dxgi=n,b"}
        env.pop("MEMGOV_LIMIT_MB", None)
        if a.limit_mb:
            env["MEMGOV_LIMIT_MB"] = str(a.limit_mb)
        try:
            shutil.copyfile(wrapper, placed)
            if a.launch:
                with open(settings, "x", encoding="ascii") as f:
                    f.write(f"[memgov]\ntrace={windows_trace}\n" + (f"limit_mb={a.limit_mb}\n" if a.limit_mb else ""))
                samples, end, code = record_external(a.launch, exe, a.timeout, stop)
            else:
                samples, end, code = record(command, env, exe, a.timeout, stop)
        except macos.Unreadable as e:
            # antes de abrir el juego: después, un fallo así solo deja un hueco
            print(tr("not measured: {why}", why=show(e)), file=sys.stderr)
            return 3
        finally:
            for path in (placed, settings):
                if os.path.exists(path):
                    os.remove(path)
        text = ""
        if os.path.exists(trace):
            with open(trace, encoding="utf-8", errors="replace") as f:
                text = f.read()
    r = summarize(profile, exe, text, samples, end, code, a.timeout, a.limit_mb)
    path = save(a.out, profile.id, r)
    print(table(r) + "\n  " + tr("report: {path}", path=path))
    return 0 if r["status"] == "measured" else 3


if __name__ == "__main__":
    sys.exit(main())
