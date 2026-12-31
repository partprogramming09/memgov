"""Compara informes del mismo juego sin límite y con límite: ¿usa menos memoria si cree que tiene menos?"""
import argparse
import json
import sys
from statistics import median

from . import FORMAT
from .text import show, t, tr

# Dos repeticiones de un juego real difirieron un 0,5 %; por debajo de esto no se afirma nada.
MIN_DROP = 0.05
SAME = ("layer", "graphics_version", "wine_version", "game", "end", "timeout_s")
NEEDED = {*SAME, "v", "status", "peak_mb", "limit_mb", "lowered_answers", "stutters"}


LESS, MORE, SAME_USE, NOT_ASKED, NOT_APPLIED = t("uses less"), t("uses more"), t("no effect"), t("did not ask"), t("not applied")
MEANING = {
    LESS: t("the game heeds the limit"),
    MORE: t("the second version uses more memory"),
    SAME_USE: t("it saw the limit and its use did not change"),
    NOT_ASKED: t("it never asked about memory, or the limit was not below the real one"),
    NOT_APPLIED: t("the layer does not let that answer be changed"),
}
BUILD_MEANING = {
    LESS: t("the second version uses less memory"),
    MORE: t("the second version uses more memory"),
    SAME_USE: t("no clear difference in memory"),
}


class NotComparable(Exception):
    pass


def compare(base, limited):
    if not base or not limited:
        raise NotComparable(t("at least one report of each side is needed"))
    for r in base + limited:
        if isinstance(r, dict) and r.get("v", FORMAT) != FORMAT:
            raise NotComparable(t("a report was made by another version of memgov: measure again"))
        if not isinstance(r, dict) or not NEEDED <= set(r):
            raise NotComparable(t("a report lacks the expected fields"))
        if r["status"] != "measured" or not r["peak_mb"] or r["end"] == "interrupted":
            raise NotComparable(t("a report was not measured to the end"))
    for k in SAME:
        if len({r[k] for r in base + limited}) > 1:
            raise NotComparable(t("the reports differ in {field}", field=k))
    if any(r["limit_mb"] is not None for r in base):
        raise NotComparable(t("a base report was measured with a limit"))
    if len({r["limit_mb"] for r in limited}) > 1 or limited[0]["limit_mb"] is None:
        raise NotComparable(t("the limited reports must use a limit, and the same one"))
    before, after = [r["peak_mb"] for r in base], [r["peak_mb"] for r in limited]
    drop = 1 - median(after) / median(before)
    if any(r["lowered_answers"] is None for r in limited):
        verdict = NOT_APPLIED
    elif not all(r["lowered_answers"] for r in limited):
        verdict = NOT_ASKED
    elif max(after) < min(before) and drop >= MIN_DROP:
        verdict = LESS
    else:
        verdict = SAME_USE
    return {"verdict": verdict, "limit_mb": limited[0]["limit_mb"], "before_mb": before, "after_mb": after,
            "drop": round(drop, 3), "stutters_before": [len(r["stutters"]) for r in base],
            "stutters_after": [len(r["stutters"]) for r in limited], "hint_only": min(len(base), len(limited)) < 2}


def compare_builds(before, after):
    """Compara informes del mismo juego entre dos versiones o capas (A vs B), usando `memory_breakdown.own_mb` si existe."""
    if not before or not after:
        raise NotComparable(t("at least one report of each side is needed"))
    needed = {"v", "game", "end", "timeout_s", "status", "peak_mb", "stutters"}
    for r in before + after:
        if isinstance(r, dict) and r.get("v", FORMAT) != FORMAT:
            raise NotComparable(t("a report was made by another version of memgov: measure again"))
        if not isinstance(r, dict) or not needed <= set(r):
            raise NotComparable(t("a report lacks the expected fields"))
        if r["status"] != "measured" or not r["peak_mb"] or r["end"] == "interrupted":
            raise NotComparable(t("a report was not measured to the end"))
    for k in ("game", "end", "timeout_s"):
        if len({r[k] for r in before + after}) > 1:
            raise NotComparable(t("the reports differ in {field}", field=k))
    peak_a, peak_b = [r["peak_mb"] for r in before], [r["peak_mb"] for r in after]
    has_split = all(isinstance(r.get("memory_breakdown"), dict) and r["memory_breakdown"].get("own_mb") for r in before + after)
    own_a = [r["memory_breakdown"]["own_mb"] for r in before] if has_split else None
    own_b = [r["memory_breakdown"]["own_mb"] for r in after] if has_split else None
    gfx_a = [r["memory_breakdown"]["graphics_mb"] for r in before] if has_split else None
    gfx_b = [r["memory_breakdown"]["graphics_mb"] for r in after] if has_split else None
    sig_a, sig_b = (own_a, own_b) if has_split else (peak_a, peak_b)
    change = (median(sig_b) - median(sig_a)) / median(sig_a)
    if max(sig_b) < min(sig_a) and change <= -MIN_DROP:
        verdict = LESS
    elif min(sig_b) > max(sig_a) and change >= MIN_DROP:
        verdict = MORE
    else:
        verdict = SAME_USE
    return {
        "verdict": verdict, "signal": "own_mb" if has_split else "peak_mb",
        "before_mb": peak_a, "after_mb": peak_b,
        "own_before_mb": own_a, "own_after_mb": own_b,
        "graphics_before_mb": gfx_a, "graphics_after_mb": gfx_b,
        "change": round(change, 3),
        "stutters_before": [len(r["stutters"]) for r in before],
        "stutters_after": [len(r["stutters"]) for r in after],
        "hint_only": min(len(before), len(after)) < 2,
    }


def main(argv=None):
    p = argparse.ArgumentParser(prog="memgov.compare", description=tr(
        "Compares reports of the same game without and with a limit, or between two versions/layers (--before and --after)."))
    p.add_argument("--base", nargs="+", help=tr("reports without a limit"))
    p.add_argument("--limited", nargs="+", help=tr("reports with --limit-mb"))
    p.add_argument("--before", nargs="+", help=tr("reports of the first version or layer"))
    p.add_argument("--after", nargs="+", help=tr("reports of the second version or layer"))
    a = p.parse_args(argv)
    limit_mode = bool(a.base or a.limited)
    build_mode = bool(a.before or a.after)
    if limit_mode == build_mode or (limit_mode and not (a.base and a.limited)) or (build_mode and not (a.before and a.after)):
        p.error(tr("use either --base with --limited, or --before with --after"))
    try:
        pair = (a.before, a.after) if build_mode else (a.base, a.limited)
        sides = []
        for paths in pair:
            side = []
            for path in paths:
                with open(path, encoding="utf-8") as f:
                    side.append(json.load(f))
            sides.append(side)
        r = compare_builds(*sides) if build_mode else compare(*sides)
    except (OSError, ValueError, NotComparable) as e:
        p.error(show(e))
    if build_mode:
        print(tr("A vs B: {verdict} ({meaning})", verdict=show(r["verdict"]), meaning=show(BUILD_MEANING[r["verdict"]]))
              + (" · " + tr("only a hint, repeat it") if r["hint_only"] else ""))
        if r["own_before_mb"]:
            print("  " + tr("own memory (footprint): {before} → {after} MB ({change:+.1f} %)",
                            before=r["own_before_mb"], after=r["own_after_mb"], change=r["change"] * 100))
            print("  " + tr("graphics memory (footprint): {before} → {after} MB",
                            before=r["graphics_before_mb"], after=r["graphics_after_mb"]))
        print("  " + tr("peak memory: {before} → {after} MB", before=r["before_mb"], after=r["after_mb"]))
        print("  " + tr("stutters: {before} → {after}", before=r["stutters_before"], after=r["stutters_after"]))
        return 0
    print(tr("limit of {mb} MB: {verdict} ({meaning})", mb=r["limit_mb"], verdict=r["verdict"], meaning=MEANING[r["verdict"]])
          + (" · " + tr("only a hint, repeat it") if r["hint_only"] else ""))
    print("  " + tr("peak memory: {before} → {after} MB ({change:+.1f} %)", before=r["before_mb"], after=r["after_mb"], change=-r["drop"] * 100))
    print("  " + tr("stutters: {before} → {after}", before=r["stutters_before"], after=r["stutters_after"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
