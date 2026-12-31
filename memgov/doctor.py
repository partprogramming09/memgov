"""Dice si este Mac está listo para medir y, si no, qué falta."""
import argparse
import os
import platform
import shutil
import subprocess
import sys
import tempfile

from . import macos
from .exam import EXAM, forget
from .observe import close, end_launcher, left_behind
from .profile import ProfileError, read
from .text import cause, show, t, tr

OK, WARNING, MISSING = t("ok"), t("warning"), t("missing")
BUILD = os.path.dirname(EXAM)
# un prefijo de Wine nuevo más los programas de prueba
FREE_GB = 2
# por encima, los tirones de un juego ya se mezclan con el swap previo (Octopath: 91 vs 0)
SWAP_WARN_MB = 4096
# arrancar en frío tarda hasta 15 s en las capas probadas
TRIAL_S = 40


def checks(target, root, env, machine=platform.machine, system=platform.system, pressure=macos.pressure, free=lambda: shutil.disk_usage("/").free, game=None, swap=macos.swap_used_mb):
    """→ [(estado, qué se miró, cómo arreglarlo)]; estado: OK, WARNING o MISSING"""
    out = []

    def add(good, what, fix, bad=MISSING):
        out.append((OK if good else bad, what, "" if good else fix))

    add(system() == "Darwin" and machine() == "arm64", t("Mac with Apple Silicon"), t("on an x86_64 Python or another computer the measurements are worthless"))
    for name, use in (("exam.exe", "exam"), ("dxgi.dll", "observe")):
        add(os.path.isfile(os.path.join(BUILD, name)), t("build/{name} (for {use})", name=name, use=use), t("use the zip of a release, which brings it, or compile with make CXX=<clang++ of llvm-mingw>"))
    if system() == "Darwin":
        try:
            calm = pressure() == 1
        except macos.Unreadable:
            calm = False
        add(calm, t("memory of the Mac without warnings"), t("close programs: with little free memory the result is worthless"), WARNING)
        try:
            used_swap = swap()
        except macos.Unreadable:
            used_swap = None
        if used_swap is not None:
            add(used_swap < SWAP_WARN_MB, t("Mac swap below {mb} MB", mb=SWAP_WARN_MB),
                t("the Mac already has {mb} MB in swap: close programs before measuring", mb=used_swap), WARNING)
    add(free() >= FREE_GB << 30, t("at least {gb} GB free on the disk", gb=FREE_GB), t("free some space"), WARNING)
    prefix = env.get("WINEPREFIX")
    add(bool(prefix), t("WINEPREFIX of its own"), t("without it your usual Wine is used: export WINEPREFIX=$(mktemp -d)"), WARNING)
    if prefix:
        add(os.path.isfile(os.path.join(prefix, "system.reg")), t("WINEPREFIX already created"),
            t("the first probe will take longer and may be cut off: create it first with wineboot"), WARNING)
    if game:
        try:
            forgotten = left_behind(os.path.dirname(os.path.abspath(game)))
            add(not forgotten, t("folder of the game without leftovers of memgov"),
                t("if memgov is not measuring now, delete {paths}", paths=", ".join(forgotten)), WARNING)
        except OSError as e:
            add(False, t("folder of the game without leftovers of memgov"), cause(e), WARNING)
    if not target:
        return out
    try:
        profile = read(target)
    except (OSError, ProfileError) as e:
        return out + [(MISSING, t("card of the layer"), cause(e))]
    add(True, t("card of the layer ({id})", id=profile.id), "")
    command = profile.command(os.path.abspath(root), "x")[0]
    add(bool(shutil.which(command)), t("program that opens the layer"), t("cannot run {path}: check --root and launch", path=command))
    return out


def trial(profile, root, exam, seconds=TRIAL_S):
    """Abre exam.exe sin argumentos: si la capa funciona, responde cómo se usa y termina. → si respondió"""
    with tempfile.TemporaryDirectory() as tmp:
        name = f"memgov_{os.path.basename(tmp)}.exe"
        exe, said = os.path.join(tmp, name), os.path.join(tmp, "said.txt")
        shutil.copy(exam, exe)
        # a un archivo: el servidor de Wine se queda abierto y una tubería esperaría por él
        with open(said, "wb") as out:
            game = subprocess.Popen(profile.command(root, exe), env={**os.environ, **profile.environment(root)}, cwd=tmp, stdin=subprocess.DEVNULL,
                                    stdout=out, stderr=subprocess.DEVNULL, start_new_session=True)
            try:
                game.wait(seconds)
            except subprocess.TimeoutExpired:
                pass
            finally:
                end_launcher(game)
                close(lambda: macos.pids_running(name, {os.getpid()}))
                forget(name)
        with open(said, "rb") as f:
            return b"ERR usage: exam" in f.read()


def main(argv=None):
    p = argparse.ArgumentParser(prog="memgov.doctor", description=tr("Says whether this Mac is ready to measure and, if not, what is missing."))
    p.add_argument("--target", help=tr("card of the layer (layers/*.json)"))
    p.add_argument("--root", help=tr("folder where it is installed"))
    p.add_argument("--game", metavar="EXE", help=tr("program of a game: looks for leftovers of a memgov that was killed"))
    a = p.parse_args(argv)
    if a.game and not os.path.isfile(a.game):
        p.error(tr("{path} does not exist", path=a.game))
    if bool(a.target) != bool(a.root):
        p.error(tr("--target and --root go together"))
    rows = checks(a.target, a.root, os.environ, game=a.game)
    prefix = os.environ.get("WINEPREFIX", "")
    # sin botella propia no se arranca nada: sería la del usuario
    if a.target and not any(state == MISSING for state, _, _ in rows) and os.path.isfile(os.path.join(prefix, "system.reg")):
        started = trial(read(a.target), os.path.abspath(a.root), EXAM)
        rows.append((OK, t("the layer opens a program"), "") if started else
                    (MISSING, t("the layer opens a program"), t("no answer in {s} s: close leftovers with wineserver -k and create another WINEPREFIX", s=TRIAL_S)))
    for state, what, fix in rows:
        print(f"{show(state):7} {show(what)}" + (f": {show(fix)}" if fix else ""))
    missing = sum(state == MISSING for state, _, _ in rows)
    print(tr("not ready to measure yet") if missing else
          tr("ready to measure") + ("" if a.target else "; " + tr("with --target and --root the layer is checked too")))
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
