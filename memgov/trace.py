"""Lee la traza del wrapper: una línea JSON por mensaje. Ante la duda falla; nunca devuelve un número parcial."""
import json
from typing import Dict, List, NamedTuple, Optional, Tuple

from .text import t


class TraceError(Exception):
    pass


class NotMeasured(Exception):
    pass


class Trace(NamedTuple):
    frames_ms: List[float]
    budget_queries: Optional[int]  # None: la capa no dejó contarlas
    lowered: Optional[int]  # respuestas rebajadas por el simulador; None: sin límite, o la capa no lo dejó aplicar
    clean_end: bool
    memory: Optional[Dict[str, int]]  # totales de recursos gráficos al final; None: la capa no dejó contarlos
    live_peak: Optional[int]  # bytes creados y aún sin destruir, en su punto más alto
    memory_at: List[Tuple[float, int, int]]  # (segundo, bytes creados, bytes destruidos), cada 10 s o más y al final: separa la carga de la partida


FIELDS = {
    "start": {"qpc": int, "freq": int, "unix_ms": (int, float)},
    "tick": {"frames": list, "budget_queries": (int, type(None)), "lowered": (int, type(None)), "dropped": int, "memory": (dict, type(None))},
    "end": {},
}
MEMORY = {"made", "made_bytes", "gone", "gone_bytes", "unsized", "untagged", "offered", "reclaimed", "evicted", "resident"}


def _memory(now, before, number):
    if set(now) != MEMORY or not all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in now.values()):
        raise TraceError(t("line {n}: invalid memory counts", n=number))
    if now["gone"] > now["made"] or now["gone_bytes"] > now["made_bytes"] or before and any(now[k] < before[k] for k in MEMORY):
        raise TraceError(t("line {n}: the memory counts do not add up", n=number))
    return now


def _message(line, number):
    try:
        m = json.loads(line)
    except ValueError:
        raise TraceError(t("line {n}: not JSON", n=number))
    if not isinstance(m, dict) or m.get("v") != 1 or m.get("t") not in FIELDS:
        raise TraceError(t("line {n}: unknown message or version", n=number))
    fields = FIELDS[m["t"]]
    if set(m) != {"v", "t", *fields} or not all(isinstance(m[k], kind) for k, kind in fields.items()):
        raise TraceError(t("line {n}: fields are missing or have another type", n=number))
    return m


def parse(text: str) -> Trace:
    if not text:
        raise NotMeasured(t("the wrapper was never loaded"))
    if not text.endswith("\n"):
        raise TraceError(t("the last line is cut"))
    lines = text.splitlines()
    start = _message(lines[0], 1)
    if start["t"] != "start" or start["freq"] <= 0:
        raise TraceError(t("line 1: no valid start"))
    frames, queries, lowered, ended, last = [], None, None, False, start["qpc"]
    memory = peak = None
    memory_at = []
    for number, line in enumerate(lines[1:], 2):
        m = _message(line, number)
        if ended or m["t"] == "start":
            raise TraceError(t("line {n}: message out of place", n=number))
        if m["t"] == "end":
            ended = True
            continue
        if m["dropped"]:
            raise TraceError(t("line {n}: the wrapper lost {lost} frames", n=number, lost=m["dropped"]))
        for q in m["frames"]:
            if not isinstance(q, int) or q < last:
                raise TraceError(t("line {n}: invalid frame time", n=number))
            last = q
            frames.append(start["unix_ms"] + (q - start["qpc"]) * 1000 / start["freq"])
        queries, lowered = m["budget_queries"], m["lowered"]
        if m["memory"] is None:
            memory = peak = None
        else:
            memory = _memory(m["memory"], memory, number)
            peak = max(peak or 0, memory["made_bytes"] - memory["gone_bytes"])
            at = (last - start["qpc"]) / start["freq"]
            if not memory_at or at - memory_at[-1][0] >= 10:
                memory_at.append((round(at, 1), memory["made_bytes"], memory["gone_bytes"]))
    if memory and memory_at[-1][1:] != (memory["made_bytes"], memory["gone_bytes"]):
        memory_at.append((round((last - start["qpc"]) / start["freq"], 1), memory["made_bytes"], memory["gone_bytes"]))
    return Trace(frames, queries, lowered, ended, memory, peak, memory_at)
