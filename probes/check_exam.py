#!/usr/bin/env python3
"""Pone a prueba el propio examen en una capa real: fallos sembrados que debe notar y rarezas sanas que no debe acusar."""
import argparse
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from memgov import exam, macos  # noqa: E402
from memgov.observe import on_stop, temporary_prefix  # noqa: E402
from memgov.profile import load  # noqa: E402

BLAME, FINE = ("breaks",), ("passes", "improvable")
OFFERS = [("reclaim_lies", BLAME, "it changed (1 of 16)"), ("reclaim_silent", BLAME, "16 of 16 without an answer"), ("offer_refuses", BLAME, "refuses a valid call"),
          ("reclaim_admits", FINE, ""), ("reclaim_true_is_2", FINE, ""), ("reclaim_answers", FINE, ""), ("offer_absent", ("not implemented",), ""), ("offer_gpu_lost", ("inconclusive",), "lost the graphics")]
CASES = [("mem_reset", "undo_lies", BLAME, "it changed (1 of 16)"), ("mem_reset", "reset_neighbours", BLAME, "had to keep"), ("mem_reset", "reset_frees", ("passes",), ""),
         ("mem_reset", "reset_uncounted", ("improvable",), "written again"), ("mem_reset", "reset_unlocks", BLAME, "protection of read-only"),
         *((probe, *case) for probe in ("cycles11", "cycles12", "shaders11", "shaders12") for case in (("grows", ("improvable",), "it keeps some"),
                                       # las capas de verdad ya guardan algo de cada shader de DX11: con esa base no puede salir limpio
                                       ("hoards", FINE if probe == "shaders11" else ("passes",), ""))),
         ("pipelines12", "pipelines_bloat", ("improvable",), "an input layout adds"),
         ("pipelines12", "grows", ("improvable",), "it keeps some"),
         ("pipelines12", "hoards", ("passes",), ""),
         *((probe, *case) for probe in ("offer_texture", "offer_buffer") for case in OFFERS),
         ("destroy11", "leaks", ("improvable",), "it keeps"), ("destroy12", "leaks", ("improvable",), "it keeps"), ("destroy11", "late", ("passes",), "gave the memory back in"),
         ("reload11", "leaks", ("improvable",), "still there"), ("reload12", "leaks", ("improvable",), "still there"),
         ("evict12", "evict_mixes", BLAME, "it changed (1 of 16)"), ("evict12", "evict_absent", ("not implemented",), ""),
         ("samplers12", "samplers_run_out", BLAME, "256 of 512"), ("samplers12", "samplers_one_wrong", BLAME, "1 of 512"),
         ("samplers12", "samplers_all_wrong", ("inconclusive",), "even with few"), ("samplers12", "samplers_rounded", ("passes",), ""),
         ("samplers12", "samplers_refused", BLAME, "refuses a valid call"), ("samplers12", "samplers_no_memory", ("inconclusive",), "CreateDescriptorHeap"),
         ("timestamps12", "heaps_run_out", ("improvable",), "6 of 12"), ("timestamps12", "heaps_blank", BLAME, "1 of 12"), ("timestamps12", "heaps_same_time", ("passes",), ""),
         ("timestamps12", "heaps_absent", ("not implemented",), ""), ("timestamps12", "heaps_no_memory", ("inconclusive",), "CreateQueryHeap"),
         ("record12", "lists_kept", ("improvable",), "it keeps"), ("record12", "lists_freed", ("passes",), "gave the memory back"), ("record12", "lists_light", ("passes",), "take only"),
         ("indirect12", "lists_kept", ("improvable",), "it keeps"), ("indirect12", "lists_freed", ("improvable",), "gives them back"), ("indirect12", "lists_light", ("passes",), "take only"),
         ("budget", "budget_zero", BLAME, "no memory limit"), ("budget", "budget_too_much", ("improvable",), "1048576 MB"),
         ("budget", "budget_twice", ("improvable",), "for both")]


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
    on_stop(lambda *_: stop.set())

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
    with temporary_prefix(os.path.abspath(a.root), dict(os.environ)) as run_env:
        old_prefix = os.environ.get("WINEPREFIX")
        if "WINEPREFIX" in run_env and run_env["WINEPREFIX"] != old_prefix:
            os.environ["WINEPREFIX"] = run_env["WINEPREFIX"]
        try:
            with ThreadPoolExecutor(exam.AT_ONCE) as pool:
                good = sum(pool.map(one, cases))
        finally:
            if old_prefix is None:
                os.environ.pop("WINEPREFIX", None)
            else:
                os.environ["WINEPREFIX"] = old_prefix
    print(f"{good} of {len(cases)} as expected")
    return 0 if good == len(cases) else 1


if __name__ == "__main__":
    sys.exit(main())
