"""Lecturas de macOS desde fuera del proceso, sin administrador."""
import ctypes
import errno
import functools
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
import unicodedata
from typing import NamedTuple

from .text import t

PS_TRIES, PS_REST_S, PS_MAX_S = 3, 0.2, 10


class Unreadable(OSError):
    """No se pudo leer; no es lo mismo que leer un cero ni que no haber procesos."""


@functools.lru_cache(None)
def _open_libc():
    return ctypes.CDLL("/usr/lib/libSystem.dylib", use_errno=True)


def _libc():
    # al usarla y no al importar: así el resto de memgov y sus tests corren en cualquier sistema
    if sys.platform != "darwin":
        raise Unreadable(t("memory can be read only on a Mac"))
    return _open_libc()


def _sysctl(name, size):
    buf, n = ctypes.create_string_buffer(size), ctypes.c_size_t(size)
    if _libc().sysctlbyname(name, buf, ctypes.byref(n), None, 0) or n.value != size:
        raise Unreadable(t("macOS did not answer {name}", name=name.decode()))
    return buf.raw


def swap_pages_read():
    """Páginas traídas del swap en todo el Mac desde que arrancó.

    No se usa host_statistics64 (la de vm_stat): si se le pregunta seguido repite respuestas de hasta 1 s atrás.
    """
    return struct.unpack("<Q", _sysctl(b"vm.compressor.swapper.swapins_total", 8))[0]


def swap_used_mb():
    return struct.unpack_from("<Q", _sysctl(b"vm.swapusage", 32), 16)[0] >> 20


def pressure():
    return struct.unpack("<i", _sysctl(b"kern.memorystatus_vm_pressure_level", 4))[0]


def _rusage(pid, version):
    """proc_pid_rusage tal cual, o None si el proceso ya no existe; si existe y no se deja leer, Unreadable."""
    buf = ctypes.create_string_buffer(512)
    if _libc().proc_pid_rusage(pid, version, buf):
        code = ctypes.get_errno()
        if code == errno.ESRCH:
            return None
        raise Unreadable(t("the memory of a process could not be read: {why}", why=os.strerror(code)))
    return buf.raw


class Details(NamedTuple):
    peak_mb: int  # el máximo de toda la vida del proceso: no se escapa ni un pico entre dos lecturas
    wired_mb: int  # lo que ni se comprime ni va al disco; en un juego, casi todo lo que la gráfica usa en ese instante
    written: int  # bytes escritos en el disco


class Snapshot(NamedTuple):
    footprint_mb: int
    disk_read: int
    peak_mb: int
    wired_mb: int
    written: int
    cpu_ns: int = 0


def details(pid):
    raw = _rusage(pid, 4)
    if raw is None:
        return None
    wired, written, peak = (struct.unpack_from("<Q", raw, at)[0] for at in (56, 152, 240))
    return Details(peak >> 20, wired >> 20, written)


def snapshot(pid):
    """Una sola lectura v4 con footprint, disco, pico, wired y CPU: evita llamar dos veces al kernel en observe."""
    raw = _rusage(pid, 4)
    if raw is None:
        return None
    user, system, wired, foot, read, written, peak = (struct.unpack_from("<Q", raw, at)[0] for at in (16, 24, 56, 72, 144, 152, 240))
    return Snapshot(foot >> 20, read, peak >> 20, wired >> 20, written, user + system)


GRAPHICS_CATS = ("ioaccelerator", "iosurface", "agx", "metal")
OWN_CATS = ("untagged", "malloc")


def parse_footprint(data):
    """JSON de `footprint -j` → reparto en MB (gráfica, capa/app propia, resto), o None si no es válido."""
    procs = data.get("processes") if isinstance(data, dict) else None
    if not procs or not isinstance(procs[0], dict):
        return None
    proc = procs[0]
    total = proc.get("footprint")
    cats = proc.get("categories")
    if not isinstance(total, int) or total <= 0 or not isinstance(cats, dict) or not cats:
        return None
    graphics = own = other = 0
    for name, info in cats.items():
        if not isinstance(info, dict):
            continue
        size = info.get("dirty", 0) + info.get("swapped", 0)
        low = name.lower()
        if any(tag in low for tag in GRAPHICS_CATS):
            graphics += size
        elif any(tag in low for tag in OWN_CATS):
            own += size
        else:
            other += size
    return {"total_mb": total >> 20, "graphics_mb": graphics >> 20, "own_mb": own >> 20, "other_mb": other >> 20}


def memory_breakdown(pid, timeout=15):
    """Reparto de memoria con `footprint -p <pid> -j` (sin sudo). Pensado solo para el cierre de una sesión."""
    if sys.platform != "darwin":
        return None
    with tempfile.NamedTemporaryFile(suffix=".json") as tmp:
        try:
            done = subprocess.run(["footprint", "-p", str(pid), "-j", tmp.name], capture_output=True, text=True, timeout=timeout)
            if done.returncode != 0:
                return None
            with open(tmp.name, encoding="utf-8") as f:
                return parse_footprint(json.load(f))
        except (OSError, ValueError, subprocess.SubprocessError):
            return None


def decompressed_pages():
    """Páginas descomprimidas en todo el Mac desde que arrancó. Puede ir 1 s atrasada: vale para una partida, no para un tirón."""
    try:
        said = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=10, check=True).stdout
        return int(re.search(r"^Decompressions:\s+(\d+)", said, re.MULTILINE).group(1))
    except (OSError, subprocess.SubprocessError, AttributeError):
        raise Unreadable(t("macOS did not answer {name}", name="vm_stat"))


def gpu_limit_mb():
    """Tope de memoria de la gráfica puesto a mano (iogpu.wired_limit_mb); 0 es el que trae macOS, None si no lo dice."""
    try:
        return struct.unpack("<i", _sysctl(b"iogpu.wired_limit_mb", 4))[0]
    except Unreadable:
        return None


def usage(pid):
    """(MB ocupados, bytes leídos del disco), o None si el proceso ya no existe; si existe y no se deja leer, Unreadable."""
    raw = _rusage(pid, 2)
    return raw and (struct.unpack_from("<Q", raw, 72)[0] >> 20, struct.unpack_from("<Q", raw, 144)[0])


def _processes():
    """Líneas de `ps`. Con el Mac sin memoria puede fallar una vez: se repite, porque «no contestó» no es «no hay ninguno»."""
    for n in range(PS_TRIES):
        if n:
            time.sleep(PS_REST_S)
        try:
            done = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, encoding="utf-8", errors="replace", timeout=PS_MAX_S,
                                  # con LC_ALL=C cambia las tildes por códigos y el juego no se encontraría
                                  env={**os.environ, "LC_ALL": "en_US.UTF-8"})
        except (OSError, subprocess.TimeoutExpired):
            continue
        if done.returncode == 0 and done.stdout.strip():
            return done.stdout.splitlines()
    raise Unreadable(t("the list of processes could not be read"))


def pids_running(exe_name, excluded):
    """Procesos cuyo primer argumento es ese .exe, con carpeta o sin ella según cómo se abrió: así lo muestra Wine."""
    # una tilde se puede escribir de dos formas, y Wine no siempre conserva la del disco
    same = lambda text: unicodedata.normalize("NFC", text)
    whole_name = re.compile(r'(?:^|[\\/])(' + re.escape(same(exe_name)) + r')(?=$|[\s"])', re.IGNORECASE)
    found = []
    for row in _processes():
        pid, _, command = same(row).strip().partition(" ")
        if not pid.isdigit():
            # resto de una orden que llevaba un salto de línea
            continue
        name = whole_name.search(command)
        head = command[:name.start(1)] if name else ""
        # si antes hay otro programa, el juego es solo su argumento
        if name and " /" not in head and not re.search(r'\.exe["\s]', head, re.IGNORECASE) and int(pid) not in excluded:
            found.append(int(pid))
    return found


def machine():
    """Lo que tiene que ser igual para comparar dos informes, sin nada que identifique al usuario."""
    _libc()

    def said(*command):
        try:
            return subprocess.run(command, capture_output=True, text=True, timeout=10, check=True).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            raise Unreadable(t("macOS did not answer {name}", name=command[0]))

    return {"macos": said("sw_vers", "-productVersion"), "chip": said("sysctl", "-n", "machdep.cpu.brand_string"),
            "ram_mb": struct.unpack("<Q", _sysctl(b"hw.memsize", 8))[0] >> 20,
            "battery": "Battery Power" in said("pmset", "-g", "batt"), "swap_used_mb": swap_used_mb(), "pressure": pressure(), "gpu_limit_mb": gpu_limit_mb()}
