"""Lecturas de macOS desde fuera del proceso, sin administrador."""
import ctypes
import errno
import functools
import os
import re
import struct
import subprocess
import sys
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


def details(pid):
    raw = _rusage(pid, 4)
    if raw is None:
        return None
    wired, written, peak = (struct.unpack_from("<Q", raw, at)[0] for at in (56, 152, 240))
    return Details(peak >> 20, wired >> 20, written)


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
