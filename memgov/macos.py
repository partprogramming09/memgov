"""Lecturas de macOS desde fuera del proceso, sin administrador."""
import ctypes
import re
import struct
import subprocess

_libc = ctypes.CDLL("/usr/lib/libSystem.dylib", use_errno=True)


def _sysctl(name, size):
    buf, n = ctypes.create_string_buffer(size), ctypes.c_size_t(size)
    if _libc.sysctlbyname(name, buf, ctypes.byref(n), None, 0) or n.value != size:
        raise OSError(ctypes.get_errno(), f"cannot read {name.decode()}")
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


def usage(pid):
    """(MB ocupados, bytes leídos del disco), o None si el proceso ya no existe."""
    buf = ctypes.create_string_buffer(512)
    if _libc.proc_pid_rusage(pid, 2, buf):
        return None
    return struct.unpack_from("<Q", buf.raw, 72)[0] >> 20, struct.unpack_from("<Q", buf.raw, 144)[0]


def pids_running(exe_name, excluded):
    """Procesos cuyo primer argumento es ese .exe, con carpeta o sin ella según cómo se abrió: así lo muestra Wine."""
    rows = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, errors="replace").stdout
    whole_name = re.compile(r'(?:^|[\\/])(' + re.escape(exe_name) + r')(?=$|[\s"])', re.IGNORECASE)
    found = []
    for row in rows.splitlines():
        pid, _, command = row.strip().partition(" ")
        name = whole_name.search(command)
        head = command[:name.start(1)] if name else ""
        # si antes hay otro programa, el juego es solo su argumento
        if name and " /" not in head and not re.search(r'\.exe["\s]', head, re.IGNORECASE) and int(pid) not in excluded:
            found.append(int(pid))
    return found


def machine():
    """Lo que tiene que ser igual para comparar dos informes, sin nada que identifique al usuario."""
    said = lambda *c: subprocess.run(c, capture_output=True, text=True, timeout=10).stdout.strip()
    return {"macos": said("sw_vers", "-productVersion"), "chip": said("sysctl", "-n", "machdep.cpu.brand_string"),
            "ram_mb": struct.unpack("<Q", _sysctl(b"hw.memsize", 8))[0] >> 20,
            "battery": "Battery Power" in said("pmset", "-g", "batt"), "swap_used_mb": swap_used_mb(), "pressure": pressure()}
