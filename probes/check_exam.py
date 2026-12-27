#!/usr/bin/env python3
"""Pone a prueba el propio examen en una capa real: fallos sembrados que debe notar y rarezas sanas que no debe acusar."""
import argparse
import os
import signal
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from memgov import exam, macos  # noqa: E402
from memgov.profile import load  # noqa: E402

BLAME, FINE = ("breaks",), ("passes", "improvable")
OFFERS = [("reclaim_lies", BLAME, "it changed (1 of 16)"), ("reclaim_silent", BLAME, "16 of 16 without an answer"), ("offer_refuses", BLAME, "refuses a valid call"),
          ("reclaim_admits", FINE, ""), ("reclaim_true_is_2", FINE, ""), ("reclaim_answers", FINE, ""), ("offer_absent", ("not implemented",), ""), ("offer_gpu_lost", ("inconclusive",), "lost the graphics")]
CASES = [("mem_reset", "undo_lies", BLAME, "it changed (1 of 16)"), ("mem_reset", "reset_neighbours", BLAME, "had to keep"), ("mem_reset", "reset_frees", ("passes",), ""),
         *((probe, *case) for probe in ("offer_texture", "offer_buffer") for case in OFFERS),
         ("destroy11", "leaks", ("improvable",), "it keeps"), ("destroy12", "leaks", ("improvable",), "it keeps"), ("destroy11", "late", ("passes",), "gave the memory back in"),
         ("reload11", "leaks", ("improvable",), "still there"), ("reload12", "leaks", ("improvable",), "still there"),
         ("evict12", "evict_mixes", BLAME, "it changed (1 of 16)"), ("evict12", "evict_absent", ("not implemented",), ""),
         ("budget", "budget_zero", BLAME, "no memory limit"), ("budget", "budget_too_much", ("improvable",), "1048576 MB")]


def main():
    p = argparse.ArgumentParser(description="Checks the exam itself on a real layer, with planted faults and with odd but healthy layers.")
    p.add_argument("--target", required=True, help="card of the layer (layers/*.json)")
    p.add_argument("--plant", help="only the cases with this fault")
    p.add_argument("--root", required=True, help="folder where it is installed")
    a = p.parse_args()
    with open(a.target, encoding="utf-8") as f:
        layer = load(f.read())
    program, ram_mb = os.path.join(HERE, "build", "planted.exe"), macos.machine()["ram_mb"]
    if not os.path.isfile(program):
        p.error("build/planted.exe is missing: compile it with make")

    stop = threading.Event()
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: stop.set())

    def one(case):
        probe, plant, wanted, why = case
        planted = layer._replace(env={**layer.env, "MEMGOV_PLANT": plant})
        steps, cut = exam.run_once(planted, os.path.abspath(a.root), program, probe, 256, 7, 90, stop)
        verdict, reason = (exam.UNKNOWN, cut) if cut else exam.judge(probe, 256, steps, ram_mb)
        good = verdict in wanted and why in reason
        print(f"{'ok  ' if good else 'FAIL'} {probe:13} {plant:16} {verdict}: {reason}", flush=True)
        return good

    cases = [c for c in CASES if c[0] in exam.offered(layer.api) and a.plant in (None, c[1])]
    if not cases:
        p.error("no case has that fault")
    with ThreadPoolExecutor(exam.AT_ONCE) as pool:
        good = sum(pool.map(one, cases))
    print(f"{good} of {len(cases)} as expected")
    return 0 if good == len(cases) else 1


if __name__ == "__main__":
    sys.exit(main())
