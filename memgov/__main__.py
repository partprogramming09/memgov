"""Un solo comando para todo: memgov <orden> [opciones]."""
import importlib
import sys

from . import VERSION
from .text import show, t, tr

COMMANDS = {"doctor": t("says whether this Mac is ready to measure, and what is missing"),
            "exam": t("examines a layer without any game; with --baseline, tells whether it got worse"),
            "observe": t("measures a game: stutters, swap, peak memory and graphics memory"),
            "compare": t("compares reports of a game without and with a memory limit"),
            "release": t("says whether a game releases memory while it is played"),
            "auto": t("plays a route by itself and compares (needs sidescreen)"),
            "clean": t("removes leftover caches, temporary Wine prefixes and discarded screenshots"),
            "live": t("opens a local web dashboard to view reports and live measurements"),
            "mcp": t("lets an AI agent use all of this (it is the agent who starts it)")}


def usage():
    return "\n".join([tr("usage: memgov COMMAND [options]"), "", *(f"  {k:8} {show(v)}" for k, v in COMMANDS.items()), "",
                      tr("\"memgov COMMAND --help\" explains each one.")])


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args[:1] in (["-h"], ["--help"]):
        print(usage())
        return 0
    if args[:1] == ["--version"]:
        print(f"memgov {VERSION}")
        return 0
    if not args or args[0] not in COMMANDS:
        print(usage(), file=sys.stderr)
        return 2
    return importlib.import_module(f"memgov.{args[0]}").main(args[1:])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        # con el texto como salida daría 1, que en el examen significa que la capa incumple
        print(tr("interrupted"), file=sys.stderr)
        sys.exit(130)
