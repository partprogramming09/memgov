"""Función pura: fotogramas y muestras → tirones y si coinciden con lecturas del swap."""
from bisect import bisect_left, bisect_right
from statistics import median
from collections.abc import Sequence
from typing import NamedTuple

from .text import t

COINCIDES, APART, UNSURE = t("coincides"), t("does not coincide"), t("inconclusive")
CAUSE_SWAP, CAUSE_DISK, CAUSE_CPU, CAUSE_WAITING = "swap", "disk", "cpu", "waiting"

# Puntos de partida sin datos de juegos detrás; se revisan al medir juegos reales.
WARMUP_FRAMES = 60
STUTTER_FACTOR = 2.5
STUTTER_MIN_MS = 33.0
MAX_SAMPLE_GAP_MS = 250.0
# Si fuera de los tirones también se lee del swap, uno cualquiera podría coincidir por azar.
MAX_CHANCE = 0.3
# Menos que esto no explica un tirón. Medido en dos capas: los de verdad leen a más de 100 MB/s; en paradas sin relación, el juego leyó a menos de 0,3.
MIN_BYTES_PER_MS = 1024


class Sample(NamedTuple):
    t_ms: float
    disk_bytes: int | None  # leídos por el juego, sea swap o archivos; None: no se pudo leer
    swap_pages: int  # traídas del swap en todo el Mac
    pressure: int
    footprint_mb: int
    cpu_ms: float = 0.0  # tiempo de CPU acumulado del proceso (0 si no se midió)


class Stutter(NamedTuple):
    at_ms: float
    length_ms: float
    label: str
    cause: str | None = None


class Verdict(NamedTuple):
    enough: bool
    stutters: list[Stutter]
    chance_step: float


def _swapped(a, b, bytes_needed=1):
    """Hacen falta las dos señales: el disco solo puede ser un archivo, y el swap solo puede ser de otro programa."""
    return a.disk_bytes is not None and b.disk_bytes is not None \
        and b.disk_bytes - a.disk_bytes >= bytes_needed and b.swap_pages > a.swap_pages


def _window(start, end, times):
    return bisect_right(times, start) - 1, bisect_left(times, end)


def _label(window, length_ms, samples, times, chance_step):
    lo, hi = window
    if lo < 0 or hi >= len(times):
        return UNSURE
    if any(b - a > MAX_SAMPLE_GAP_MS for a, b in zip(times[lo:hi], times[lo + 1:hi + 1])):
        return UNSURE
    if any(s.disk_bytes is None for s in samples[lo:hi + 1]):
        return UNSURE
    if not _swapped(samples[lo], samples[hi]):
        return APART
    if not _swapped(samples[lo], samples[hi], length_ms * MIN_BYTES_PER_MS):
        return UNSURE
    return UNSURE if 1 - (1 - chance_step) ** (hi - lo) > MAX_CHANCE else COINCIDES


def _classify_cause(window, length_ms, samples, label):
    """Clasifica qué ocurría durante el tirón cuando no coincide con swap (disco, CPU o espera)."""
    if label == COINCIDES:
        return CAUSE_SWAP
    if label != APART:
        return None
    lo, hi = window
    a, b = samples[lo], samples[hi]
    if a.disk_bytes is not None and b.disk_bytes is not None and b.disk_bytes - a.disk_bytes >= length_ms * MIN_BYTES_PER_MS:
        return CAUSE_DISK
    if b.cpu_ms > a.cpu_ms and (b.cpu_ms - a.cpu_ms) >= length_ms * 0.5:
        return CAUSE_CPU
    return CAUSE_WAITING


def judge(frames_ms: Sequence[float], samples: Sequence[Sample]) -> Verdict:
    times = [s.t_ms for s in samples]
    gaps = [b - a for a, b in zip(frames_ms, frames_ms[1:])]
    found = []
    for i in range(WARMUP_FRAMES, len(gaps)):
        usual = median(gaps[i - WARMUP_FRAMES:i])
        if gaps[i] >= max(STUTTER_MIN_MS, STUTTER_FACTOR * usual):
            found.append((frames_ms[i], gaps[i], _window(frames_ms[i], frames_ms[i + 1], times)))
    inside = {step for _, _, (lo, hi) in found for step in range(lo, hi)}
    calm = [_swapped(a, b, (b.t_ms - a.t_ms) * MIN_BYTES_PER_MS) for i, (a, b) in enumerate(zip(samples, samples[1:])) if i not in inside]
    chance = sum(calm) / len(calm) if calm else 0.0
    stutters = []
    for at, ms, w in found:
        lbl = _label(w, ms, samples, times, chance)
        stutters.append(Stutter(at, ms, lbl, _classify_cause(w, ms, samples, lbl)))
    return Verdict(len(gaps) > WARMUP_FRAMES, stutters, chance)


def rejudge(frames_ms: Sequence[float], samples: Sequence[Sample]) -> list[dict]:
    """Re-clasifica tirones a partir de lecturas crudas guardadas (.raw.json.gz) con la lógica actual."""
    v = judge(frames_ms, samples)
    first = frames_ms[0] if frames_ms else 0
    return [{"at_s": round((s.at_ms - first) / 1000, 2), "ms": round(s.length_ms, 1), "swap": s.label, "cause": s.cause}
            for s in v.stutters]
