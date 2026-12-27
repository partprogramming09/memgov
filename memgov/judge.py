"""Función pura: fotogramas y muestras → tirones y si coinciden con lecturas del swap."""
from bisect import bisect_left, bisect_right
from statistics import median
from typing import List, NamedTuple, Optional, Sequence

from .text import t

COINCIDES, APART, UNSURE = t("coincides"), t("does not coincide"), t("inconclusive")

# Puntos de partida sin datos de juegos detrás; se revisan al medir juegos reales.
WARMUP_FRAMES = 60
STUTTER_FACTOR = 2.5
STUTTER_MIN_MS = 33.0
MAX_SAMPLE_GAP_MS = 250.0
# Si fuera de los tirones también se lee del swap, uno cualquiera podría coincidir por azar.
MAX_CHANCE = 0.3


class Sample(NamedTuple):
    t_ms: float
    disk_bytes: Optional[int]  # leídos por el juego, sea swap o archivos; None: no se pudo leer
    swap_pages: int  # traídas del swap en todo el Mac
    pressure: int
    footprint_mb: int


class Stutter(NamedTuple):
    at_ms: float
    length_ms: float
    label: str


class Verdict(NamedTuple):
    enough: bool
    stutters: List[Stutter]
    chance_step: float


def _swapped(a, b):
    """Hacen falta las dos señales: el disco solo puede ser un archivo, y el swap solo puede ser de otro programa."""
    return a.disk_bytes is not None and b.disk_bytes is not None \
        and b.disk_bytes > a.disk_bytes and b.swap_pages > a.swap_pages


def _window(start, end, times):
    return bisect_right(times, start) - 1, bisect_left(times, end)


def _label(window, samples, times, chance_step):
    lo, hi = window
    if lo < 0 or hi >= len(times):
        return UNSURE
    if any(b - a > MAX_SAMPLE_GAP_MS for a, b in zip(times[lo:hi], times[lo + 1:hi + 1])):
        return UNSURE
    if any(s.disk_bytes is None for s in samples[lo:hi + 1]):
        return UNSURE
    if not _swapped(samples[lo], samples[hi]):
        return APART
    return UNSURE if 1 - (1 - chance_step) ** (hi - lo) > MAX_CHANCE else COINCIDES


def judge(frames_ms: Sequence[float], samples: Sequence[Sample]) -> Verdict:
    times = [s.t_ms for s in samples]
    gaps = [b - a for a, b in zip(frames_ms, frames_ms[1:])]
    found = []
    for i in range(WARMUP_FRAMES, len(gaps)):
        usual = median(gaps[i - WARMUP_FRAMES:i])
        if gaps[i] >= max(STUTTER_MIN_MS, STUTTER_FACTOR * usual):
            found.append((frames_ms[i], gaps[i], _window(frames_ms[i], frames_ms[i + 1], times)))
    inside = {step for _, _, (lo, hi) in found for step in range(lo, hi)}
    calm = [_swapped(a, b) for i, (a, b) in enumerate(zip(samples, samples[1:])) if i not in inside]
    chance = sum(calm) / len(calm) if calm else 0.0
    return Verdict(len(gaps) > WARMUP_FRAMES,
                   [Stutter(at, ms, _label(w, samples, times, chance)) for at, ms, w in found], chance)
