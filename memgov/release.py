"""Dice si un juego suelta memoria gráfica mientras se juega, sin contar la carga, a partir de informes del observador."""
import argparse
import json
import sys

from . import FORMAT
from .text import cause, show, t, tr

# Provisional, decidido antes de medir juegos.
MIN_RELEASED = 0.10


class NotAnswered(Exception):
    pass


def _rows(value):
    count = lambda v: isinstance(v, int) and not isinstance(v, bool) and v >= 0
    if not isinstance(value, list) or not all(
            isinstance(r, list) and len(r) == 3 and isinstance(r[0], (int, float)) and count(r[1]) and count(r[2]) and r[1] >= r[2] for r in value):
        raise NotAnswered(t("the memory counts over time are not valid"))
    if any(b[i] < a[i] for a, b in zip(value, value[1:]) for i in range(3)):
        raise NotAnswered(t("the memory counts over time go back"))
    return value


def released(report, from_s):
    """`from_s`: segundo, desde que se abrió la parte gráfica, en que ya se está jugando."""
    if not isinstance(report, dict) or not {"status", "graphics"} <= set(report):
        raise NotAnswered(t("not a report of memgov observe"))
    if report.get("v") != FORMAT:
        raise NotAnswered(t("the report was made by another version of memgov: measure again"))
    if report["status"] != "measured":
        raise NotAnswered(t("the report was not measured"))
    g = report["graphics"]
    if g is None:
        raise NotAnswered(t("the layer did not let the memory be counted"))
    if not isinstance(g, dict) or not {"made_destroyed_mb_at_s", "unknown_size", "offered", "evicted"} <= set(g):
        raise NotAnswered(t("the report has no memory counts"))
    if g["unknown_size"]:
        raise NotAnswered(t("{n} pieces of unknown size", n=g["unknown_size"]))
    # se empieza en la primera lectura posterior: la anterior aún puede llevar carga
    rows = [r for r in _rows(g["made_destroyed_mb_at_s"]) if r[0] >= from_s]
    if len(rows) < 2:
        raise NotAnswered(t("there are not two readings after loading"))
    live = max(made - gone for _, made, gone in rows)
    if not live:
        raise NotAnswered(t("the game had no graphics memory"))
    destroyed = rows[-1][2] - rows[0][2]
    share = destroyed / live
    return {"verdict": t("releases") if share >= MIN_RELEASED else t("barely releases"), "destroyed_mb": destroyed, "live_mb": live,
            "share": round(share, 3), "seconds": round(rows[-1][0] - rows[0][0], 1), "lends": bool(g["offered"] or g["evicted"])}


def main(argv=None):
    p = argparse.ArgumentParser(prog="memgov.release", description=tr(
        "Says whether a game releases graphics memory while it is played, leaving loading out, from reports of memgov observe."))
    p.add_argument("--from-s", type=float, required=True, help=tr("second when loading ends"))
    p.add_argument("reports", nargs="+")
    a = p.parse_args(argv)
    code = 0
    for path in a.reports:
        try:
            with open(path, encoding="utf-8") as f:
                r = released(json.load(f), a.from_s)
        except (OSError, ValueError, NotAnswered) as e:
            print(f"{path}: " + tr("no answer: {why}", why=cause(e)))
            code = 3
            continue
        print(f"{path}: {show(r['verdict'])}: " + tr("in {seconds} s it destroyed {destroyed_mb} MB; it held {live_mb} MB at once ({percent:.0f} %)",
                                                       seconds=r["seconds"], destroyed_mb=r["destroyed_mb"], live_mb=r["live_mb"], percent=r["share"] * 100)
              + ("; " + tr("at some point it lent or set aside pieces") if r["lends"] else ""))
    return code


if __name__ == "__main__":
    sys.exit(main())
