"""Lanza un juego con el wrapper al lado y dice si sus tirones coinciden con lecturas del swap."""
import argparse
import contextlib
import gzip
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
try:
    import fcntl
except ImportError:
    fcntl = None

from . import FORMAT, live, macos
from .judge import APART, COINCIDES, UNSURE, Sample, judge
from .profile import ProfileError, read
from .text import cause, show, t, tr
from .trace import NotMeasured, TraceError, parse

PERIOD_S = 0.05
APPEAR_S = 240
# hay lanzadores que se van antes de que el juego se vea: lo que se le espera
GONE_S = 3
# cerrar un juego tarda menos; por encima, al final no hubo imagen y se dice
SILENT_S = 5
WRAPPER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", "dxgi.dll")
LOCK_PATH = os.path.join(tempfile.gettempdir(), "memgov.lock")
_REAL_USAGE = macos.usage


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


def wrapper_for(exe):
    """La dll que ese juego puede cargar: un programa solo admite las de su propio tipo."""
    with open(exe, "rb") as f:
        head = f.read(4096)
    pe = int.from_bytes(head[60:64], "little")
    # los ARM64EC se presentan como x86_64 y cargan las de x86_64
    if head[:2] == b"MZ" and head[pe:pe + 6] == b"PE\0\0\x64\xaa":
        return WRAPPER.replace(".dll", "arm64.dll")
    return WRAPPER.replace(".dll", "32.dll") if is_32bit(exe) else WRAPPER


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


@contextlib.contextmanager
def measurement_lock():
    """Evita que dos sesiones de memgov (CLI, scripts o MCP) midan a la vez y se estropeen los números."""
    if fcntl is None or os.environ.get("MEMGOV_NO_LOCK") == "1":
        yield
        return
    with open(LOCK_PATH, "a+", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise OSError(t("another memgov measurement is already running on this Mac"))
        try:
            lock.seek(0)
            lock.truncate()
            lock.write(f"{os.getpid()}\n")
            lock.flush()
            yield
        finally:
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass


@contextlib.contextmanager
def temporary_prefix(root, env):
    """Si no hay WINEPREFIX propio y la capa trae wine/wineserver, crea uno temporal y lo borra al acabar."""
    if not root or env.get("WINEPREFIX"):
        yield env
        return
    wine = os.path.join(root, "bin", "wine")
    server = os.path.join(root, "bin", "wineserver")
    if not (os.access(wine, os.X_OK) and os.access(server, os.X_OK)):
        yield env
        return
    work = tempfile.mkdtemp(prefix="memgov-prefix-")
    prefix = os.path.join(work, "prefix")
    os.mkdir(prefix)
    run_env = {**env, "WINEPREFIX": prefix}
    run_env.setdefault("WINEDEBUG", "-all")
    try:
        boot_env = {**run_env, "WINEDLLOVERRIDES": "mscoree=;mshtml="}
        subprocess.run([wine, "wineboot", "-u"], env=boot_env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120, check=True)
        subprocess.run([server, "-w"], env=run_env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120, check=True)
        yield run_env
    finally:
        try:
            subprocess.run([server, "-k"], env=run_env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
            time.sleep(1)
        except (OSError, subprocess.SubprocessError):
            pass
        shutil.rmtree(work, ignore_errors=True)


def writable(folder):
    """Falla ahora y no al guardar: enterarse al final perdería la medición entera."""
    os.makedirs(folder, exist_ok=True)
    with tempfile.TemporaryFile(dir=folder):
        pass


def on_stop(action):
    """También al cerrar la ventana del terminal: sin eso quedarían el juego abierto y la dll en su carpeta."""
    for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        # con nohup se pidió justo lo contrario: seguir aunque se cierre
        if s != signal.SIGHUP or signal.getsignal(s) != signal.SIG_IGN:
            signal.signal(s, action)


class Usage:
    """Suma lo leído del disco por los procesos del juego, sin saltos cuando aparece o se cierra uno."""

    def __init__(self):
        self.last, self.read, self.peak_mb, self.wired_mb, self.breakdown, self.biggest_pid = {}, 0, None, None, None, None
        self.last_cpu, self.cpu_ms = {}, 0.0

    def update(self, pids):
        """→ (MB del mayor, bytes leídos); None si no se vio ninguno o si alguno no se dejó leer"""
        now, unread = {}, {}
        fast = macos.usage is _REAL_USAGE
        for pid in pids:
            try:
                if fast:
                    snap = macos.snapshot(pid)
                    u = (snap.footprint_mb, snap.disk_read) if snap else None
                else:
                    snap, u = None, macos.usage(pid)
            except macos.Unreadable:
                # se guarda lo último que se supo: al volver a leerlo se cuenta también lo de en medio
                unread[pid] = self.last.get(pid)
                continue
            if u:
                now[pid] = u
                if snap is not None:
                    self.peak_mb = max(self.peak_mb or 0, snap.peak_mb)
                    self.wired_mb = max(self.wired_mb or 0, snap.wired_mb)
                    if snap.cpu_ns:
                        prev_cpu = self.last_cpu.get(pid)
                        if prev_cpu is not None and snap.cpu_ns >= prev_cpu:
                            self.cpu_ms += (snap.cpu_ns - prev_cpu) / 1e6
                        self.last_cpu[pid] = snap.cpu_ns
                else:
                    self._note(pid)
        if now:
            self.biggest_pid = max(now, key=lambda p: now[p][0])
        self.read += sum(u[1] - self.last[pid] for pid, u in now.items() if pid in self.last)
        self.last = {**{pid: read for pid, read in unread.items() if read is not None}, **{pid: u[1] for pid, u in now.items()}}
        return max((u[0] for u in now.values()), default=0), self.read if now and not unread else None

    def capture_breakdown(self, pids):
        """Foto única de `footprint` al terminar la medición, antes de cerrar el juego: nunca pausa los fotogramas."""
        if not pids:
            return
        target = self.biggest_pid if self.biggest_pid in pids else pids[-1]
        self.breakdown = macos.memory_breakdown(target)


    def _note(self, pid):
        """Los máximos de verdad, para el informe; si no se dejan leer se quedan como estaban."""
        try:
            d = macos.details(pid)
        except macos.Unreadable:
            return
        if d:
            self.peak_mb, self.wired_mb = max(self.peak_mb or 0, d.peak_mb), max(self.wired_mb or 0, d.wired_mb)


def decompressed():
    try:
        return macos.decompressed_pages()
    except macos.Unreadable:
        return None


def sample(usage, pids):
    size, read = usage.update(pids)
    return Sample(time.time() * 1000, read, macos.swap_pages_read(), macos.pressure(), size, round(usage.cpu_ms, 2))


def follow(samples, usage, pids, hub=None, begun=None, label=""):
    """Añade una muestra; si macOS no contesta queda un hueco, y un tirón dentro de un hueco sale «sin concluir»."""
    try:
        s = sample(usage, pids)
        samples.append(s)
        if hub is not None:
            at_s = round(time.monotonic() - begun, 2) if begun is not None else len(samples)
            hub.publish("sample", {"at_s": at_s, "mb": s.footprint_mb, "wired_mb": usage.wired_mb or 0, "label": label})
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
        found = pids()
        if not found:
            return
        for pid in found:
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


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def look(running, known):
    """Los procesos del juego ahora; si macOS no da la lista, los conocidos que sigan vivos: el juego no se ha cerrado por eso."""
    try:
        return running()
    except macos.Unreadable:
        return [pid for pid in known if alive(pid)]


def record_external(command, exe, timeout, stop, usage=None, hub=None):
    """Lo mismo que `record` con un juego que abre otro programa (Steam): se espera a que aparezca y se mide desde ahí."""
    name, usage = os.path.basename(exe), usage or Usage()
    others = {os.getpid(), *macos.pids_running(name, set())}
    running = lambda: macos.pids_running(name, others)
    # sin esperar a que termine: Steam abierto desde la orden se queda ahí mientras se juega, y al acabar se deja como está
    opener = subprocess.Popen(command, shell=True, stdin=subprocess.DEVNULL, stdout=2, start_new_session=True)
    until, pids, samples, failed = time.monotonic() + APPEAR_S, [], [], None
    try:
        while not pids and not stop.is_set() and time.monotonic() < until:
            stop.wait(0.5)
            pids = look(running, pids)
            if opener.poll() and not pids:
                failed = failed or time.monotonic()
                # pudo fallar después de abrirlo: se espera a verlo antes de darlo por perdido
                if time.monotonic() - failed > GONE_S:
                    raise subprocess.CalledProcessError(opener.returncode, command)
        begun = looked = time.monotonic()
        end = "timeout" if pids else "interrupted" if stop.is_set() else "not started"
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
            follow(samples, usage, pids, hub=hub, begun=begun, label=name)
            stop.wait(PERIOD_S)
        usage.capture_breakdown(pids)
    finally:
        close(running)
    return samples, end, None


def record(command, env, exe, timeout, stop, usage=None, hub=None):
    """→ (muestras, motivo de fin, código de salida)"""
    pids, looked, usage = [], 0.0, usage or Usage()
    # si ya había otra copia abierta, ni se mide ni se cierra
    others = {os.getpid(), *macos.pids_running(os.path.basename(exe), set())}
    samples = [sample(usage, pids)]
    name, begun = os.path.basename(exe), time.monotonic()
    # lo que escribe el juego va con los errores: la salida es solo el resultado
    game = subprocess.Popen(command, env=env, cwd=os.path.dirname(exe), stdin=subprocess.DEVNULL, stdout=2, start_new_session=True)
    end, running, left, seen = "timeout", lambda: macos.pids_running(name, others), None, False
    try:
        while time.monotonic() - begun < timeout:
            if stop.is_set():
                end = "interrupted"
                break
            just_left = left is None and game.poll() is not None
            if just_left:
                left = time.monotonic()
            if just_left or time.monotonic() - looked > 1:
                pids, looked = look(running, pids), time.monotonic()
                seen = seen or bool(pids)
            # el lanzador puede irse antes que el juego: manda el juego
            if left is not None and not pids and (seen or time.monotonic() - left > GONE_S):
                end = "exit"
                break
            follow(samples, usage, pids, hub=hub, begun=begun, label=name)
            stop.wait(PERIOD_S)
        usage.capture_breakdown(pids)
    finally:
        end_launcher(game)
        close(running)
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


def silent_end(frames_ms, samples):
    """Segundos que el juego siguió abierto tras su última imagen: un juego colgado no da ningún tirón más, y sin esto parecería sano."""
    alive = [s.t_ms for s in samples if s.footprint_mb]
    return round(max(0, alive[-1] - frames_ms[-1]) / 1000, 1) if alive and frames_ms else None


def save_raw(report_path, frames_ms, samples):
    """Guarda fotogramas y muestras en un .raw.json.gz al lado del informe (~15–75 KB) para poder rejuzgar sin volver a jugar."""
    base = report_path[:-5] if report_path.endswith(".json") else report_path
    raw_path = base + ".raw.json.gz"
    payload = {
        "v": 1,
        "frames_ms": [round(t, 2) for t in frames_ms],
        "samples": [[round(s.t_ms, 1), s.disk_bytes, s.swap_pages, s.pressure, s.footprint_mb, round(s.cpu_ms, 2)] for s in samples],
    }
    with gzip.open(raw_path, "wt", encoding="utf-8") as f:
        json.dump(payload, f, separators=(",", ":"))
    return os.path.basename(raw_path)


def load_raw(report_path):
    """Lee el .raw.json.gz asociado a un informe → (frames_ms, [Sample, ...])."""
    with open(report_path, encoding="utf-8") as f:
        rep = json.load(f)
    name = rep.get("raw_readings")
    if not name:
        raise FileNotFoundError(t("the report has no saved raw readings"))
    raw_path = os.path.join(os.path.dirname(os.path.abspath(report_path)), name)
    with gzip.open(raw_path, "rt", encoding="utf-8") as f:
        data = json.load(f)
    return data["frames_ms"], [Sample(*row) for row in data["samples"]]


def summarize(profile, exe, text, samples, end, code, timeout, limit_mb, usage=None, decompressed_mb=None, raw_readings=None):
    out = {"v": FORMAT, "layer": profile.id, "graphics_version": profile.graphics_version,
           "wine_version": profile.wine_version, "game": os.path.basename(exe), "end": end, "exit_code": code,
           "timeout_s": timeout, "limit_mb": limit_mb, "lowered_answers": None,
           "peak_mb": max(s.footprint_mb for s in samples) or None,
           "exact_peak_mb": usage and usage.peak_mb, "wired_peak_mb": usage and usage.wired_mb,
           "memory_breakdown": usage and usage.breakdown, "raw_readings": raw_readings,
           "mb_every_10s": curve(samples),
           "max_pressure": max(s.pressure for s in samples),
           "game_disk_mb": max((s.disk_bytes or 0) for s in samples) >> 20,
           "mac_swap_pages": samples[-1].swap_pages - samples[0].swap_pages,
           "mac_decompressed_mb": decompressed_mb, "mac_gpu_limit_mb": macos.gpu_limit_mb()}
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
            "clean_end": trace.clean_end, "silent_end_s": silent_end(trace.frames_ms, samples), "swap_between_stutters": round(v.chance_step, 3),
            "stutters": [{"at_s": round((s.at_ms - first) / 1000, 2), "ms": round(s.length_ms, 1), "swap": s.label,
                          **({"cause": s.cause} if s.cause else {})}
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
        if (r["silent_end_s"] or 0) > SILENT_S:
            lines.append("  " + tr("no picture in the last {s} s it was open: frozen, loading, minimized or closing", s=r["silent_end_s"]))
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
              "  " + tr("highest instant: {peak}   in use by the GPU at once, at most: {wired}   decompressed in RAM (whole Mac): {done}",
                       **{k: unknown if r[f] is None else f"{r[f]} MB" for k, f in (("peak", "exact_peak_mb"), ("wired", "wired_peak_mb"), ("done", "mac_decompressed_mb"))}),
              *(["  " + tr("memory breakdown at end: own {own_mb} MB   graphics {graphics_mb} MB   other {other_mb} MB", **r["memory_breakdown"])]
                if r.get("memory_breakdown") else []),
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
    p.add_argument("--live", action="store_true", help=tr("start the local web dashboard and stream readings in real time"))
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
    wrapper = wrapper_for(exe)
    if not os.path.isfile(wrapper):
        p.error(tr("{path} does not exist", path=wrapper))
    try:
        profile = read(a.target)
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
    try:
        writable(a.out)
    except OSError as e:
        p.error(f"--out: {show(e)}")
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
    on_stop(lambda *_: stop.set())
    usage, before = Usage(), decompressed()
    try:
        with measurement_lock(), live.live_session(a.live, a.out) as hub:
            with tempfile.TemporaryDirectory() as tmp:
                trace = os.path.join(tmp, "trace.jsonl")
                asked = {**os.environ, **profile.environment(root)}
                overrides = asked.get("WINEDLLOVERRIDES", "")
                windows_trace = "Z:" + trace.replace("/", "\\")
                env = {**asked, "MEMGOV_TRACE": windows_trace,
                       "WINEDLLOVERRIDES": (overrides + ";" if overrides else "") + "dxgi=n,b"}
                env.pop("MEMGOV_LIMIT_MB", None)
                if a.limit_mb:
                    env["MEMGOV_LIMIT_MB"] = str(a.limit_mb)
                try:
                    shutil.copyfile(wrapper, placed)
                    if a.launch:
                        with open(settings, "x", encoding="ascii") as f:
                            f.write(f"[memgov]\ntrace={windows_trace}\n" + (f"limit_mb={a.limit_mb}\n" if a.limit_mb else ""))
                        samples, end, code = record_external(a.launch, exe, a.timeout, stop, usage, hub=hub)
                    else:
                        with temporary_prefix(root, env) as run_env:
                            samples, end, code = record(command, run_env, exe, a.timeout, stop, usage, hub=hub)
                finally:
                    for path in (placed, settings):
                        if os.path.exists(path):
                            os.remove(path)
                text = ""
                if os.path.exists(trace):
                    with open(trace, encoding="utf-8", errors="replace") as f:
                        text = f.read()
            after = decompressed()
            # las páginas de un Mac con Apple Silicon son de 16 KB
            unpacked = None if None in (before, after) else (after - before) >> 6
            r = summarize(profile, exe, text, samples, end, code, a.timeout, a.limit_mb, usage, unpacked)
            path = save(a.out, profile.id, r)
            try:
                trace_parsed = parse(text) if text else None
                raw_name = save_raw(path, trace_parsed.frames_ms if trace_parsed else [], samples)
                r["raw_readings"] = raw_name
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(r, f, ensure_ascii=False, indent=1)
            except (NotMeasured, TraceError, OSError):
                pass
            print(table(r) + "\n  " + tr("report: {path}", path=path))
            if hub is not None:
                rel = os.path.relpath(path, os.path.abspath(a.out)).replace(os.sep, "/")
                hub.finish(a.out, rel)
    except (OSError, subprocess.SubprocessError) as e:
        # el juego no llegó a abrirse; después, un fallo al leer macOS solo deja un hueco
        print(tr("not measured: {why}", why=show(e)), file=sys.stderr)
        return 3
    return 0 if r["status"] == "measured" else 3


if __name__ == "__main__":
    sys.exit(main())
