"""De los pasos de una prueba y el consumo medido a un veredicto. Sin archivos ni sistema."""
from collections import Counter

from . import FORMAT
from .text import t

WINE, GRAPHICS = t("Wine"), t("graphics")
PROBES = {"mem_reset": WINE, "offer_texture": GRAPHICS, "offer_buffer": GRAPHICS, "destroy11": GRAPHICS,
          "destroy12": GRAPHICS, "reload11": GRAPHICS, "reload12": GRAPHICS, "evict12": GRAPHICS,
          "cycles11": GRAPHICS, "cycles12": GRAPHICS, "shaders11": GRAPHICS, "shaders12": GRAPHICS, "pipelines12": GRAPHICS,
          "samplers12": GRAPHICS, "timestamps12": GRAPHICS,
          "record12": GRAPHICS, "indirect12": GRAPHICS, "budget": GRAPHICS}
GROUPS = {"mem_reset": "memory", "offer_texture": "correctness", "offer_buffer": "correctness", "destroy11": "memory",
          "destroy12": "memory", "reload11": "memory", "reload12": "memory", "evict12": "memory",
          "cycles11": "leaks", "cycles12": "leaks", "shaders11": "leaks", "shaders12": "leaks", "pipelines12": "leaks",
          "samplers12": "limits", "timestamps12": "limits", "record12": "memory", "indirect12": "memory", "budget": "limits"}
# modo → (repeticiones por defecto, pruebas incluidas, parar antes si discrepan)
MODES = {
    "deterministic": (1, {p for p, g in GROUPS.items() if g in ("limits", "correctness")}, False),
    "quick": (1, {p for p, g in GROUPS.items() if g != "leaks"}, False),
    "daily": (3, {p for p, g in GROUPS.items() if g != "leaks"}, True),
    "precise": (5, set(PROBES), False),
    "stress": (1, {"record12", "indirect12", "evict12", "destroy12", "budget"}, False),
}


def select_probes(able, probes=None, mode=None, groups=None, dx=None):
    """Elige las pruebas en el orden de PROBES según modo, área y versión de DirectX."""
    chosen = set(probes) if probes else (MODES[mode][1] & set(able) if mode else set(able))
    if groups:
        chosen &= {p for p, g in GROUPS.items() if g in groups}
    if dx == "11":
        chosen &= {p for p in PROBES if p.endswith("11") or p.startswith("offer_")}
    elif dx == "12":
        chosen &= {p for p in PROBES if p.endswith("12")}
    return [p for p in PROBES if p in chosen]
# las que no miden memoria desde fuera: hacen su trabajo y cuentan el resultado en un solo paso
ANSWER = {"budget": "budget", "samplers12": "samplers", "timestamps12": "heaps"}
FREED, KEPT = 0.9, 0.1
# las que sueltan algo y esperan a que baje
LETS_GO = ("destroy11", "destroy12", "record12", "indirect12")
# cuánto ocupa lo grabado lo decide la capa, no `size_mb`; por debajo de esto no hay nada que valga la pena devolver
LIGHT_MB = {"record12": 32, "indirect12": 64}
# el principio y tres vueltas iguales: la primera llena las reservas con tope; si las otras dos suben, no se ve el tope
LAPS = ("start", "lap1", "lap2", "lap3")
# el consumo quieto baila hasta 2 MB: por debajo del doble en una vuelta no se afirma nada
GROWS_MB = 4
# las capas DX11 probadas guardan unos 64 MB para la siguiente carga: con pruebas pequeñas parecerían texturas viejas
PILED, PILED_MB = 0.5, 128
# E_NOTIMPL, E_NOINTERFACE, DXGI_ERROR_UNSUPPORTED y HRESULT de ERROR_NOT_SUPPORTED
NOT_OFFERED = {0x80004001, 0x80004002, 0x887A0004, 0x80070032}
# sin memoria (tres formas), gráfica perdida, colgada o reiniciada: le pasa al Mac en ese momento, no prueba nada de la capa
# el compilador de shaders lo pone Wine: que le falte algo no dice nada de la parte gráfica
COMPILER = {"D3DCompile", "d3dcompiler_47"}
NO_MEMORY = {0x8007000E, 0x80070008, 0x800705AF}
PASSING = NO_MEMORY | {0x887A0005, 0x887A0006, 0x887A0007}
OK, BROKEN, BETTER, ABSENT, UNKNOWN = t("passes"), t("breaks"), t("improvable"), t("not implemented"), t("inconclusive")
GAVE_BACK = t("it gave the memory back")

FIELDS = {"empty": set(), "plain": {"count"}, "filled": set(), "released": {"hr"}, "done": {"wine"}, "error": {"what", "hr"},
          "restored": {"hr", "count", "answered", "changed", "damaged"},
          "budget": {"hr", "budget_mb", "other_mb", "cookie", "told_at_once", "notice_hr", "other_hr"}, "rewritten": {"unlocked"}, **{lap: {"count"} for lap in LAPS},
          "samplers": {"hr", "spare_hr", "count", "made", "few_wrong", "wrong"}, "heaps": {"hr", "count", "made", "spare_hr", "blank"}}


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
        if not isinstance(message[k], int) or isinstance(message[k], bool) or message[k] < (step in LAPS):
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
        if e["hr"] in NOT_OFFERED and e["what"] not in COMPILER:
            return ABSENT, t("the layer does not offer what the probe asks for ({what}, {hr:#x})", what=e["what"], hr=e["hr"])
        return UNKNOWN, t("the probe failed in {what} ({hr:#x})", what=e["what"], hr=e["hr"])
    if probe.startswith(("cycles", "shaders")):
        return _laps(steps)
    if probe == "pipelines12":
        return _pipelines(steps)
    reloads = probe.startswith("reload")
    needed = [ANSWER[probe]] if probe in ANSWER else ["empty", "filled"] + ([] if reloads else ["released"])
    refused = "released" in steps and failed(steps["released"]["hr"])
    if probe not in LETS_GO and probe not in ANSWER and not reloads and not refused:
        needed.append("restored")
    if probe == "mem_reset" and not refused:
        needed.append("rewritten")
    missing = [s for s in needed + ["done"] if s not in steps]
    if missing:
        return UNKNOWN, t("the probe never reached the step {step}", step=missing[0])
    if probe == "budget":
        return _budget(steps["budget"], ram_mb)
    if probe == "samplers12":
        return _samplers(steps["samplers"])
    if probe == "timestamps12":
        return _timestamps(steps["heaps"])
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
    if probe == "mem_reset" and "rewritten" in steps and steps["rewritten"]["unlocked"]:
        # https://learn.microsoft.com/windows/win32/api/memoryapi/nf-memoryapi-virtualalloc: con MEM_RESET no se mira flProtect
        return BROKEN, t("it changed the protection of read-only pages, which MEM_RESET must ignore")
    empty, filled, after = (steps[s]["mb"] for s in ("empty", "filled", "released"))
    if None in empty + filled + after:
        return UNKNOWN, t("the memory use could not be read")
    if probe in LIGHT_MB:
        return _lists(probe, empty[-1], filled[-1], after, released["at_s"][-1])
    if filled[-1] - empty[-1] < FREED * size_mb:
        return UNKNOWN, t("the {size} MB filled cannot be seen from outside (+{seen} MB)", size=size_mb, seen=filled[-1] - empty[-1])
    if probe in LETS_GO:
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
    if freed >= FREED and probe == "mem_reset":
        again = steps["rewritten"]["mb"][-1]
        if again is None:
            return UNKNOWN, t("the memory use could not be read")
        if steps["rewritten"].get("restless"):
            return UNKNOWN, t("the memory use never settled after writing again")
        if again - empty[-1] < FREED * size_mb:
            return BETTER, t("it gave the memory back, but once written again only {mb} of {size} MB count: macOS sees less than the game uses",
                             mb=max(0, again - empty[-1]), size=size_mb)
    if freed >= FREED:
        return OK, GAVE_BACK
    if freed <= KEPT:
        return BETTER, t("it answers well, but gives nothing back in 5 s")
    return UNKNOWN, t("it gave back a part ({share:.0%})", share=freed)


def _lists(probe, empty, filled, after, last_s):
    """Microsoft no dice cuánto puede ocupar lo grabado ni cuándo vuelve: aquí nada llega a incumplimiento."""
    took, kept = filled - empty, max(0, after[-1] - empty)
    if took < LIGHT_MB[probe]:
        return OK, t("its command lists take only {mb} MB", mb=max(0, took))
    if probe == "indirect12":
        # aunque lo devuelva después: el juego conserva sus listas entre fotogramas, y mientras tanto ocupa
        if kept <= KEPT * took:
            return BETTER, t("its finished lists hold {mb} MB for indirect draws while the game has them, and it gives them back", mb=took)
        return BETTER, t("its finished lists hold {mb} MB for indirect draws, and {s} s after letting them go it keeps {kept} MB", mb=took, s=last_s, kept=kept)
    if kept <= KEPT * took:
        # cuánto ocupó va en el motivo: devolverlo todo no quita que el máximo fuera enorme
        return OK, t("it gave the memory back, {mb} MB in {s} s", mb=took, s=last_s)
    if after[-5:][0] - after[-1] > KEPT * took / 10:
        return UNKNOWN, t("it gives it back slowly: after {s} s it still keeps {kept} MB", s=last_s, kept=kept)
    return BETTER, t("after {s} s it keeps {kept} of the {took} MB its command lists took, with none left", s=last_s, kept=kept, took=took)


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
    if b["budget_mb"] + b["other_mb"] > ram_mb:
        # en un Mac las dos son la misma RAM; Microsoft no fija la suma, por eso no es un incumplimiento
        return BETTER, t("it announces {mb} MB of its own and {other} MB shared, and the Mac has {ram} for both", mb=b["budget_mb"], other=b["other_mb"], ram=ram_mb)
    return OK, t("it announces {mb} MB; not tested with the Mac short of memory", mb=b["budget_mb"])


def _laps(steps):
    missing = [s for s in (*LAPS, "done") if s not in steps]
    if missing:
        return UNKNOWN, t("the probe never reached the step {step}", step=missing[0])
    laps = [steps[s] for s in LAPS]
    mb = [lap["mb"][-1] for lap in laps]
    if None in mb:
        return UNKNOWN, t("the memory use could not be read")
    if any(lap.get("restless") for lap in laps):
        return UNKNOWN, t("the memory use never settled between laps")
    count, second, third = laps[-1]["count"], mb[2] - mb[1], mb[3] - mb[2]
    shown = " → ".join(map(str, mb))
    if third < GROWS_MB:
        return OK, t("after {n} made and let go, it stops growing or keeps less than {kb} KB of each: {mb} MB", n=3 * count, kb=GROWS_MB * 1024 // count, mb=shown)
    if second < 1 or second + third < 2 * GROWS_MB:
        return UNKNOWN, t("it only grew at the end, so it is not known whether it goes on: {mb} MB", mb=shown)
    return BETTER, t("it keeps some of each one let go, about {kb} KB, and no ceiling was seen: {mb} MB",
                     kb=(second + third) * 512 // count, mb=shown)


def _pipelines(steps):
    needed = ("empty", "plain", "filled", "lap1", "lap2", "lap3")
    missing = [s for s in (*needed, "done") if s not in steps]
    if missing:
        return UNKNOWN, t("the probe never reached the step {step}", step=missing[0])
    if any(steps[s].get("restless") for s in needed):
        return UNKNOWN, t("the memory use never settled between laps")
    mb0, mb1, mb2, l1, l2, l3 = (steps[s]["mb"][-1] for s in needed)
    if None in (mb0, mb1, mb2, l1, l2, l3):
        return UNKNOWN, t("the memory use could not be read")
    count = steps["plain"]["count"]
    plain_mb, layout_mb = max(0, mb1 - mb0), max(0, mb2 - mb1)
    extra_mb = layout_mb - plain_mb
    bloat_limit = max(6, count // 1024)
    if extra_mb >= bloat_limit:
        return BETTER, t("an input layout adds {mb} MB across {count} live pipelines (about {kb} KB each; {plain} vs {with_layout} MB)",
                         mb=extra_mb, count=count, kb=extra_mb * 1024 // count, plain=plain_mb, with_layout=layout_mb)
    lap_count, second, third = steps["lap3"]["count"], l2 - l1, l3 - l2
    shown = " → ".join(map(str, (l1, l2, l3)))
    if third >= GROWS_MB:
        if second < 1 or second + third < 2 * GROWS_MB:
            return UNKNOWN, t("it only grew at the end, so it is not known whether it goes on: {mb} MB", mb=shown)
        return BETTER, t("it keeps some of each one let go, about {kb} KB, and no ceiling was seen: {mb} MB",
                         kb=(second + third) * 512 // lap_count, mb=shown)
    return OK, t("{count} live pipelines without and with input layout took {plain} and {with_layout} MB, and stayed flat after release ({mb} MB)",
                 count=count, plain=plain_mb, with_layout=layout_mb, mb=shown)


def _samplers(s):
    if s["hr"] in NOT_OFFERED and not s["made"]:
        return ABSENT, t("it answers {hr:#x}", hr=s["hr"])
    # «sin memoria» solo se cree si tampoco cabe otra cosa
    if s["hr"] in PASSING - NO_MEMORY or s["hr"] in NO_MEMORY and failed(s["spare_hr"]):
        return UNKNOWN, t("the probe failed in {what} ({hr:#x})", what="CreateDescriptorHeap", hr=s["hr"])
    if failed(s["hr"]):
        return BROKEN, t("it refuses a valid call ({hr:#x})", hr=s["hr"])
    if s["few_wrong"]:
        return UNKNOWN, t("it samples wrong even with few samplers: running out of them is not the cause")
    if s["wrong"]:
        return BROKEN, t("with {count} different samplers at once, {n} of {count} read the wrong place and no call failed", n=s["wrong"], count=s["count"])
    return OK, t("{count} different samplers at once, and all read the right place", count=s["count"])


def _timestamps(h):
    hr, made, count = h["hr"], h["made"], h["count"]
    # el Mac sin memoria o sin gráfica explica también un cero: se mira antes
    if hr in PASSING - NO_MEMORY or failed(h["spare_hr"]):
        return UNKNOWN, t("the probe failed in {what} ({hr:#x})", what="CreateQueryHeap", hr=hr)
    if h["blank"]:
        return BROKEN, t("the GPU time came back as 0 in {n} of {count} query heaps", n=h["blank"], count=made)
    if not failed(hr):
        return OK, t("{count} query heaps for GPU times at once, and all answer", count=count)
    if made:
        # Microsoft no dice cuántos tienen que caber: quedarse corto es mejorable, no un incumplimiento
        return BETTER, t("it refuses more query heaps for GPU times after {n} of {count} ({hr:#x}), with memory to spare", n=made, count=count, hr=hr)
    if hr in NOT_OFFERED:
        return ABSENT, t("it answers {hr:#x}", hr=hr)
    return BROKEN, t("it refuses a valid call ({hr:#x})", hr=hr)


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


def diff(before, after, allow_diff=False):
    """Dos informes → [(prueba, veredicto antes, veredicto después)] y avisos.

    Con `allow_diff`, diferencias de versión de memgov, macOS, chip, RAM o Wine pasan a aviso orientativo.
    """
    needed = {"v", "memgov", "mac", "layer", "graphics_version", "wine_version", "wine_reported", "size_mb", "runs", "interrupted", "probes"}
    for r in (before, after):
        if isinstance(r, dict) and r.get("v", FORMAT) != FORMAT:
            raise NotComparable(t("a report was made by another version of memgov: measure again"))
        if not isinstance(r, dict) or not needed <= set(r):
            raise NotComparable(t("a report lacks the expected fields"))
    # los informes de la 0.4.1 no lo decían: eran todos de 64 bits
    if before.get("arch", "x86_64") != after.get("arch", "x86_64"):
        raise NotComparable(t("the reports differ in {field}", field="arch"))
    notes = []
    same = ["memgov", "size_mb"] + (["wine_version"] if before["layer"] == after["layer"] else [])
    for k in same:
        if before[k] != after[k]:
            why = t("the reports differ in {field}", field=k)
            if allow_diff and k != "size_mb":
                notes.append(why)
            else:
                raise NotComparable(why)
    # null es que ninguna prueba llegó a preguntarlo, no que el Wine sea otro
    ran = [r["wine_reported"] for r in (before, after)]
    if before["layer"] == after["layer"] and None not in ran and ran[0] != ran[1]:
        why = t("the card says the same, but two different Wines answered ({a} and {b})", a=ran[0], b=ran[1])
        if allow_diff:
            notes.append(why)
        else:
            raise NotComparable(why)
    for k in ("macos", "chip", "ram_mb"):
        if before["mac"][k] != after["mac"][k]:
            why = t("the reports differ in {field}", field=k)
            if allow_diff:
                notes.append(why)
            else:
                raise NotComparable(why)
    if before["wine_version"] != after["wine_version"] and before["layer"] != after["layer"]:
        notes.append(t("each layer brings its own Wine: mem_reset compares Wine, not the graphics part"))
    if before["mac"]["battery"] != after["mac"]["battery"]:
        notes.append(t("one was measured on battery and the other plugged in"))
    # los informes de la 0.5.0 no lo traen: no saberlo no es que cambiara
    if len({m["mac"].get("gpu_limit_mb") for m in (before, after)} - {None}) == 2:
        notes.append(t("the graphics memory limit of the Mac (iogpu.wired_limit_mb) was not the same"))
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
