#!/bin/bash
# Fails only when a change makes a translation layer worse at giving memory back.
#   check-layer.sh CARD ROOT BASELINE.json [memgov exam options]
# The first run saves BASELINE.json and passes; later runs compare against it.
# It uses a temporary Wine prefix and removes it. ROOT must hold bin/wine and bin/wineserver.
# Exit: 0 nothing got worse, 1 something did, 2 wrong usage or not comparable, 3 inconclusive, 4 memgov failed.
set -u
[ $# -ge 3 ] || { sed -n '2,6s/^# //p' "$0" >&2; exit 2; }
card=$1 root=$2 baseline=$3
shift 3
# so it runs from any folder; a copy of this script inside another project uses the installed memgov
home=$(cd "$(dirname "$0")/.." && pwd)
[ ! -d "$home/memgov" ] || export PYTHONPATH="$home${PYTHONPATH:+:$PYTHONPATH}"
python3 -c 'import memgov' || { echo "python3 cannot load memgov" >&2; exit 2; }
for tool in "$root/bin/wine" "$root/bin/wineserver"; do
  [ -x "$tool" ] || { echo "cannot run $tool" >&2; exit 2; }
done
[ -f "$card" ] || { echo "no such card: $card" >&2; exit 2; }

# before measuring: finding out at the end would lose the whole exam
[ -f "$baseline" ] || { [ ! -d "$baseline" ] && [ -w "$(dirname "$baseline")" ]; } || { echo "cannot save a file as $baseline" >&2; exit 2; }

work=$(mktemp -d "${TMPDIR:-/tmp}/memgov-check.XXXXXX") || exit 2
export WINEPREFIX=$work/prefix WINEDEBUG=${WINEDEBUG:--all}
cleanup() { "$root/bin/wineserver" -k 2>/dev/null; sleep 1; rm -rf "$work"; }
trap cleanup EXIT
trap 'exit 130' INT TERM HUP

mkdir "$WINEPREFIX"
# before measuring: creating the prefix would use up the time limit of the first probes
WINEDLLOVERRIDES="mscoree=;mshtml=" "$root/bin/wine" wineboot -u >"$work/boot.log" 2>&1 ||
  { echo "could not create the Wine prefix:" >&2; tail -5 "$work/boot.log" >&2; exit 2; }
"$root/bin/wineserver" -w

if [ -f "$baseline" ]; then
  python3 -m memgov exam --target "$card" --root "$root" --baseline "$baseline" "$@"
  exit $?
fi
python3 -m memgov exam --target "$card" --root "$root" --out "$work/out" "$@"
code=$?
# 1 only says the layer already has a known fault: that is exactly what a baseline is for
[ $code -le 1 ] || { echo "baseline not saved: the exam ended with $code" >&2; exit $code; }
# such a probe could never be compared later; the exam ends with 1 when there is also a known fault, and hides it
unclear=$(python3 -c 'import json, sys
print(" ".join(n for n, p in json.load(open(sys.argv[1], encoding="utf-8"))["probes"].items() if p["verdict"] == "inconclusive"))' "$work"/out/*.json) || exit 2
[ -z "$unclear" ] || { echo "baseline not saved: inconclusive in $unclear; repeat it with the Mac idle, or with more --timeout" >&2; exit 3; }
cp "$work"/out/*.json "$baseline" || exit 2
echo "baseline saved: $baseline"
