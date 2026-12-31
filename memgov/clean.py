"""Limpia cachés huérfanas de memgov, prefijos temporales de Wine y, si se pide, capturas descartadas."""
import argparse
import glob
import os
import shutil
import sys
import tempfile
import time

from .text import show, t, tr

# no se tocan carpetas tocadas hace menos de una hora: podrían ser de una sesión abierta
STALE_S = 3600
DISCARDED = ("descartada", "prueba")


def folder_size(path):
    if os.path.isfile(path) or os.path.islink(path):
        try:
            return os.lstat(path).st_size
        except OSError:
            return 0
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                pass
    return total


def find_targets(results_dir="results", screenshots=False, caches=None, tmp_dir=None, stale_s=STALE_S):
    """→ [(tipo, ruta, bytes)] de elementos seguros para borrar; nunca incluye informes .json."""
    found, now = [], time.time()
    # 1. Cachés de macOS dejadas por exam o doctor
    if caches or sys.platform == "darwin":
        base = caches or os.confstr(65538)
        for path in sorted(glob.glob(os.path.join(glob.escape(base), "*", "memgov_tmp*.exe"))):
            if os.path.isdir(path):
                found.append((t("cache"), path, folder_size(path)))
    # 2. Prefijos temporales antiguos de Wine en /tmp
    tmp = tmp_dir or tempfile.gettempdir()
    for pattern in ("memgov-prefix-*", "memgov-session-*", "memgov-check.*"):
        for path in sorted(glob.glob(os.path.join(glob.escape(tmp), pattern))):
            try:
                age = now - os.path.getmtime(path)
            except OSError:
                continue
            if os.path.isdir(path) and age >= stale_s:
                found.append((t("Wine prefix"), path, folder_size(path)))
    # 3. Capturas PNG en carpetas descartadas (solo si se pide explícitamente)
    if screenshots and results_dir and os.path.isdir(results_dir):
        for root, _, files in os.walk(results_dir):
            low = root.lower()
            if any(word in low for word in DISCARDED):
                for name in sorted(files):
                    if name.lower().endswith(".png"):
                        path = os.path.join(root, name)
                        found.append((t("screenshot"), path, folder_size(path)))
    return found


def remove_targets(targets):
    """Borra las rutas listadas → bytes liberados."""
    freed = 0
    for _, path, size in targets:
        try:
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path)
            elif os.path.exists(path):
                os.remove(path)
            freed += size
        except OSError:
            pass
    return freed


def main(argv=None):
    p = argparse.ArgumentParser(prog="memgov.clean", description=tr(
        "Finds and removes leftover caches, temporary Wine prefixes and, with --screenshots, discarded PNGs. Reports (.json) are never touched."))
    p.add_argument("--results", default="results", help=tr("folder of results to scan when using --screenshots"))
    p.add_argument("--screenshots", action="store_true", help=tr("also include PNG screenshots inside discarded folders"))
    p.add_argument("--yes", action="store_true", help=tr("actually delete what was found (without it, only shows what would be removed)"))
    a = p.parse_args(argv)
    targets = find_targets(a.results, screenshots=a.screenshots)
    if not targets:
        print(tr("nothing to clean"))
        return 0
    total_mb = sum(size for _, _, size in targets) / (1024 * 1024)
    for kind, path, size in targets[:20]:
        print("  " + tr("[{kind}] {mb:6.1f} MB  {path}", kind=show(kind), mb=size / (1024 * 1024), path=path))
    if len(targets) > 20:
        print("  " + tr("... and {n} more items", n=len(targets) - 20))
    if not a.yes:
        print(tr("would free {mb:.1f} MB across {n} items; run again with --yes to delete", mb=total_mb, n=len(targets)))
        return 0
    freed_mb = remove_targets(targets) / (1024 * 1024)
    print(tr("freed {mb:.1f} MB across {n} items", mb=freed_mb, n=len(targets)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
