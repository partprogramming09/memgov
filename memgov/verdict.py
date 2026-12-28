"""De los pasos de una prueba y el consumo medido a un veredicto. Sin archivos ni sistema."""
from collections import Counter

from . import FORMAT
from .text import t

WINE, GRAPHICS = t("Wine"), t("graphics")
PROBES = {"mem_reset": WINE, "offer_texture": GRAPHICS, "offer_buffer": GRAPHICS, "destroy11": GRAPHICS,
          "destroy12": GRAPHICS, "reload11": GRAPHICS, "reload12": GRAPHICS, "evict12": GRAPHICS, "budget": GRAPHICS}
FREED, KEPT = 0.9, 0.1
# las capas DX11 probadas guardan unos 64 MB para la siguiente carga: con pruebas pequeñas parecerían texturas viejas
PILED, PILED_MB = 0.5, 128
# E_NOTIMPL, E_NOINTERFACE, DXGI_ERROR_UNSUPPORTED y HRESULT de ERROR_NOT_SUPPORTED
NOT_OFFERED = {0x80004001, 0x80004002, 0x887A0004, 0x80070032}
# sin memoria (tres formas), gráfica perdida, colgada o reiniciada: le pasa al Mac en ese momento, no prueba nada de la capa
PASSING = {0x8007000E, 0x80070008, 0x800705AF, 0x887A0005, 0x887A0006, 0x887A0007}
OK, BROKEN, BETTER, ABSENT, UNKNOWN = t("passes"), t("breaks"), t("improvable"), t("not implemented"), t("inconclusive")
GAVE_BACK = t("it gave the memory back")

FIELDS = {"empty": set(), "filled": set(), "released": {"hr"}, "done": {"wine"}, "error": {"what", "hr"},
          "restored": {"hr", "count", "answered", "changed", "damaged"},
          "budget": {"hr", "budget_mb", "notice_hr"}}


class MessageError(Exception):
    pass


def check(message, probe):
    """→ el paso, o MessageError si no cumple el contrato"""
    if not isinstance(message, dict) or message.get("v") != 1 or message.get("probe") != probe:
        raise MessageError(t("message of another version or another probe"))
    step = message.get("step")
    if not isinstance(step, str) or step not in FIELDS or set(message) != {"v", "probe", "step"} | FIELDS[step]:
        raise MessageError(t("message with unexpected fields"))
    for k in FIELDS[step] - {"what", "wine"}:
        if not isinstance(message[k], int) or isinstance(message[k], bool) or message[k] < 0:
            raise MessageError(t("invalid value in {field}", field=k))
    if step == "error" and not isinstance(message["what"], str):
        raise MessageError(t("invalid value in {field}", field="what"))
    if step == "done" and not (isinstance(message["wine"], str) and len(message["wine"]) <= 64):
        raise MessageError(t("invalid value in {field}", field="wine"))
    return step


def failed(hr):
    return hr >= 0x80000000


def judge(probe, size_mb, steps, ram_mb):
    """`steps`: {paso: mensaje, con `mb` = consumo en cada lectura} → (veredicto, motivo)"""
    if "error" in steps:
        e = steps["error"]
        if e["hr"] in NOT_OFFERED:
            return ABSENT, t("the layer does not offer what the probe asks for ({what}, {hr:#x})", what=e["what"], hr=e["hr"])
        return UNKNOWN, t("the probe failed in {what} ({hr:#x})", what=e["what"], hr=e["hr"])
    reloads = probe.startswith("reload")
    needed = ["budget"] if probe == "budget" else ["empty", "filled"] + ([] if reloads else ["released"])
    refused = "released" in steps and failed(steps["released"]["hr"])
    if not probe.startswith("destroy") and probe != "budget" and not reloads and not refused:
        needed.append("restored")
    missing = [s for s in needed + ["done"] if s not in steps]
    if missing:
        return UNKNOWN, t("the probe never reached the step {step}", step=missing[0])
    if probe == "budget":
        return _budget(steps["budget"], ram_mb)
    if reloads:
        if steps["empty"].get("restless"):
            return UNKNOWN, t("the memory use never settled before releasing")
        return _reload(steps["empty"]["mb"][-1], steps["filled"], size_mb)

    released, back = steps["released"], steps.get("restored")
    if released["hr"] in NOT_OFFERED:
        return ABSENT, t("it answers {hr:#x}", hr=released["hr"])
    if released["hr"] in PASSING:
        return UNKNOWN, t("the Mac ran out of memory or lost the graphics while releasing ({hr:#x})", hr=released["hr"])
    if failed(released["hr"]):
        return BROKEN, t("it refuses a valid call ({hr:#x})", hr=released["hr"])
    if back:
        if back["damaged"]:
            return BROKEN, t("it lost content it had to keep")
        if back["hr"] in NOT_OFFERED:
            return ABSENT, t("it does not let the content be asked back ({hr:#x})", hr=back["hr"])
        if failed(back["hr"]):
            # Microsoft avisa de que MakeResident puede fallar y el juego debe contar con ello
            return (UNKNOWN if probe == "evict12" or back["hr"] in PASSING else BROKEN), t("asking the content back failed ({hr:#x})", hr=back["hr"])
        if back["answered"] < back["count"]:
            return BROKEN, t("it does not say whether the content was lost ({n} of {count} without an answer)",
                             n=back["count"] - back["answered"], count=back["count"])
        if back["changed"]:
            return BROKEN, t("it says the content is intact, and it changed ({n} of {count})", n=back["changed"], count=back["count"])
    empty, filled, after = (steps[s]["mb"] for s in ("empty", "filled", "released"))
    if None in empty + filled + after:
        return UNKNOWN, t("the memory use could not be read")
    if filled[-1] - empty[-1] < FREED * size_mb:
        return UNKNOWN, t("the {size} MB filled cannot be seen from outside (+{seen} MB)", size=size_mb, seen=filled[-1] - empty[-1])
    if probe.startswith("destroy"):
        kept, last_s = max(0, after[-1] - empty[-1]), released["at_s"][-1]
        if kept <= KEPT * size_mb:
            return OK, t("it gave the memory back in {s} s", s=last_s) if last_s > 5 else GAVE_BACK
        # la bajada va a saltos: se mira un tramo largo para no llamar quieto a un descanso
        if after[-5:][0] - after[-1] > KEPT * size_mb / 10:
            return UNKNOWN, t("it gives it back slowly: after {s} s it still keeps {kept} MB", s=last_s, kept=kept)
        return BETTER, t("after {s} s it keeps {kept} MB, having destroyed textures of {size} MB", s=last_s, kept=kept, size=size_mb)
    if steps["empty"].get("restless") or steps["filled"].get("restless"):
        return UNKNOWN, t("the memory use never settled before releasing")
    freed = (filled[-1] - after[-1]) / size_mb
    if freed >= FREED:
        return OK, GAVE_BACK
    if freed <= KEPT:
        return BETTER, t("it answers well, but gives nothing back in 5 s")
    return UNKNOWN, t("it gave back a part ({share:.0%})", share=freed)


def _reload(empty, filled, size_mb):
    live, peak = filled["mb"][-1], filled["peak_mb"]
    if None in (empty, live, peak):
        return UNKNOWN, t("the memory use could not be read")
    if live - empty < FREED * size_mb:
        return UNKNOWN, t("the {size} MB filled cannot be seen from outside (+{seen} MB)", size=size_mb, seen=live - empty)
    more = max(0, peak - empty - size_mb)
    if more > max(PILED * size_mb, PILED_MB):
        return BETTER, t("the old level is still there when the new one arrives: {more} MB extra, with {size} in use", more=more, size=size_mb)
    return OK, t("it releases in time: {more} MB extra, with {size} in use", more=more, size=size_mb)


def _budget(b, ram_mb):
    if b["hr"] in NOT_OFFERED:
        return ABSENT, t("it answers {hr:#x}", hr=b["hr"])
    if failed(b["hr"]) or not b["budget_mb"]:
        return BROKEN, t("it gives no memory limit")
    if b["notice_hr"] in NOT_OFFERED:
        return ABSENT, t("it gives the limit ({mb} MB), but not the notice of changes", mb=b["budget_mb"])
    if failed(b["notice_hr"]):
        return BROKEN, t("it refuses the notice of changes ({hr:#x})", hr=b["notice_hr"])
    if b["budget_mb"] > ram_mb:
        return BETTER, t("it announces {mb} MB and the Mac has {ram}", mb=b["budget_mb"], ram=ram_mb)
    return OK, t("it announces {mb} MB; not tested with the Mac short of memory", mb=b["budget_mb"])


def together(results):
    """Veredictos de las repeticiones → uno solo; si no coinciden, no se afirma nada."""
    if not results:
        return UNKNOWN, t("no repetition was made")
    votes = Counter(v for v, _ in results)
    if len(votes) == 1:
        return results[-1]
    counted = ", ".join(f"{{v{i}}} {n}" for i, (_, n) in enumerate(votes.most_common()))
    return UNKNOWN, t("it changes between repetitions: {votes}", votes=t(counted, **{f"v{i}": v for i, (v, _) in enumerate(votes.most_common())}))


def exit_code(verdicts):
    return 1 if BROKEN in verdicts else 3 if UNKNOWN in verdicts else 0


class NotComparable(Exception):
    pass


def diff(before, after):
    """Dos informes → [(prueba, veredicto antes, veredicto después)] y avisos"""
    needed = {"v", "memgov", "mac", "layer", "graphics_version", "wine_version", "wine_reported", "size_mb", "runs", "interrupted", "probes"}
    for r in (before, after):
        if isinstance(r, dict) and r.get("v", FORMAT) != FORMAT:
            raise NotComparable(t("a report was made by another version of memgov: measure again"))
        if not isinstance(r, dict) or not needed <= set(r):
            raise NotComparable(t("a report lacks the expected fields"))
    # los informes de la 0.4.1 no lo decían: eran todos de 64 bits
    if before.get("arch", "x86_64") != after.get("arch", "x86_64"):
        raise NotComparable(t("the reports differ in {field}", field="arch"))
    same = ["memgov", "size_mb"] + (["wine_version"] if before["layer"] == after["layer"] else [])
    for k in same:
        if before[k] != after[k]:
            raise NotComparable(t("the reports differ in {field}", field=k))
    # null es que ninguna prueba llegó a preguntarlo, no que el Wine sea otro
    ran = [r["wine_reported"] for r in (before, after)]
    if before["layer"] == after["layer"] and None not in ran and ran[0] != ran[1]:
        raise NotComparable(t("the card says the same, but two different Wines answered ({a} and {b})", a=ran[0], b=ran[1]))
    for k in ("macos", "chip", "ram_mb"):
        if before["mac"][k] != after["mac"][k]:
            raise NotComparable(t("the reports differ in {field}", field=k))
    notes = []
    if before["wine_version"] != after["wine_version"]:
        notes.append(t("each layer brings its own Wine: mem_reset compares Wine, not the graphics part"))
    if before["mac"]["battery"] != after["mac"]["battery"]:
        notes.append(t("one was measured on battery and the other plugged in"))
    if before["interrupted"] or after["interrupted"]:
        notes.append(t("a report was interrupted: its changes may not come from the layer"))
    if min(before["runs"], after["runs"]) < 3:
        notes.append(t("a report has fewer than 3 repetitions: it is only a hint"))
    a, b = before["probes"], after["probes"]
    rows = [(p, a[p]["verdict"] if p in a else None, b[p]["verdict"] if p in b else None) for p in PROBES if p in a or p in b]
    return rows, notes


# De peor a mejor. No tener una función es mejor que tenerla rota: el juego lo sabe y usa otro camino.
RANK = {BROKEN: 0, ABSENT: 1, BETTER: 2, OK: 3}


def gate(rows):
    """Filas de `diff` → (código de salida, pruebas que empeoraron, pruebas que no se pueden comparar)"""
    worse, unclear = [], []
    for probe, before, after in rows:
        for v in (before, after):
            if v not in (None, UNKNOWN, *RANK):
                raise NotComparable(t("unknown verdict in {probe}: {verdict}", probe=probe, verdict=v))
        if before is None:
            continue
        if UNKNOWN in (before, after) or after is None:
            unclear.append(probe)
        elif RANK[after] < RANK[before]:
            worse.append(probe)
    return 1 if worse else 3 if unclear else 0, worse, unclear
