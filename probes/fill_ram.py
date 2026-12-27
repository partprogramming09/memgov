"""Fills the RAM until macOS writes to swap, holds it and lets it go. It slows the Mac down: ask its owner first.

It stops by itself at any of its limits; when the process ends, macOS gets everything back.
"""
import argparse
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from memgov import macos  # noqa: E402

STEP_MB = 64
MIN_DISK_FREE_GB = 20
CRITICAL = 4


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--max-mb", type=int, required=True)
    p.add_argument("--swap-mb", type=int, required=True, help="stop growing when used swap has gone up by this much")
    p.add_argument("--hold", type=int, required=True, help="seconds in total before letting it go")
    a = p.parse_args()
    seed, blocks, begun = os.urandom(STEP_MB << 20), [], time.monotonic()
    first = macos.swap_used_mb()

    def swapped():
        return macos.swap_used_mb() - first

    why = "time"
    while time.monotonic() - begun < a.hold:
        if swapped() >= a.swap_mb:
            why = "swap reached"
        elif len(blocks) * STEP_MB >= a.max_mb:
            why = "memory limit"
        elif macos.pressure() >= CRITICAL:
            why = "critical pressure"
        elif shutil.disk_usage("/").free >> 30 < MIN_DISK_FREE_GB:
            why = "little disk"
        else:
            blocks.append(bytearray(seed))
            time.sleep(0.05)
            continue
        break
    print(f"FILL mb={len(blocks) * STEP_MB} swap_mb={swapped()} pressure={macos.pressure()} s={time.monotonic() - begun:.1f} stop={why}", flush=True)
    time.sleep(max(0, a.hold - (time.monotonic() - begun)))
    print(f"RELEASE swap_mb={swapped()}", flush=True)


if __name__ == "__main__":
    main()
