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


LESS, SAME_USE, NOT_ASKED, NOT_APPLIED = t("uses less"), t("no effect"), t("did not ask"), t("not applied")
MEANING = {
    LESS: t("the game heeds the limit"),
    SAME_USE: t("it saw the limit and its use did not change"),
    NOT_ASKED: t("it never asked about memory, or the limit was not below the real one"),
    NOT_APPLIED: t("the layer does not let that answer be changed"),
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


def main(argv=None):
    p = argparse.ArgumentParser(prog="memgov.compare", description=tr(
        "Compares reports of the same game without and with a limit: does it use less memory when it believes there is less?"))
    p.add_argument("--base", nargs="+", required=True, help=tr("reports without a limit"))
    p.add_argument("--limited", nargs="+", required=True, help=tr("reports with --limit-mb"))
    a = p.parse_args(argv)
    try:
        sides = []
        for paths in (a.base, a.limited):
            side = []
            for path in paths:
                with open(path, encoding="utf-8") as f:
                    side.append(json.load(f))
            sides.append(side)
        r = compare(*sides)
    except (OSError, ValueError, NotComparable) as e:
        p.error(show(e))
    print(tr("limit of {mb} MB: {verdict} ({meaning})", mb=r["limit_mb"], verdict=r["verdict"], meaning=MEANING[r["verdict"]])
          + (" · " + tr("only a hint, repeat it") if r["hint_only"] else ""))
    print("  " + tr("peak memory: {before} → {after} MB ({change:+.1f} %)", before=r["before_mb"], after=r["after_mb"], change=-r["drop"] * 100))
    print("  " + tr("stutters: {before} → {after}", before=r["stutters_before"], after=r["stutters_after"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
