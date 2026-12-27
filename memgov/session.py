"""Una orden de memgov con su propio Wine temporal. La usa mcp.py, siempre en otro proceso.

Mide mientras su entrada siga abierta. Al cerrarse, porque lo piden o porque quien la abrió murió de golpe,
para la medición y limpia: así no depende de que nadie se acuerde de avisar.
"""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

BOOT_S = 120
# observe y exam cierran el juego y escriben el informe antes de salir
END_S = 60
STOPPED = 130


def wait(process, stop, seconds=None):
    """→ el código de salida, o None si hubo que cortarlo"""
    limit = None if seconds is None else time.monotonic() + seconds
    while process.poll() is None:
        if stop.is_set() or (limit and time.monotonic() > limit):
            process.terminate()
            try:
                process.wait(END_S)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            return None
        stop.wait(0.2)
    return process.returncode


def run(root, prefix, command, stop):
    """prefix vacío: uno nuevo, que se borra al acabar; si no, ese, y no se toca."""
    server, work = os.path.join(root, "bin", "wineserver"), None
    env = {**os.environ, "MEMGOV_LANG": "en"}
    env.setdefault("WINEDEBUG", "-all")
    start = lambda args, out=None, **more: subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=out, stderr=out, env={**env, **more}, start_new_session=True)
    try:
        if prefix:
            env["WINEPREFIX"] = prefix
        else:
            work = tempfile.mkdtemp(prefix="memgov-session-")
            env["WINEPREFIX"] = os.path.join(work, "prefix")
            os.mkdir(env["WINEPREFIX"])
            print("creating a temporary Wine prefix", flush=True)
            # sin estas dos, Wine abre ventanas para ofrecer instalar .NET y Gecko
            for args in ([os.path.join(root, "bin", "wine"), "wineboot", "-u"], [server, "-w"]):
                # Wine escribe cientos de líneas al arrancar: solo importan si falla
                with open(os.path.join(work, "boot.log"), "w+b") as log:
                    code = wait(start(args, log, WINEDLLOVERRIDES="mscoree=;mshtml="), stop, BOOT_S)
                    if stop.is_set():
                        return STOPPED
                    if code != 0:
                        log.seek(0)
                        print("could not create the Wine prefix:", *log.read().decode("utf-8", "replace").splitlines()[-5:], sep="\n", flush=True)
                        return 2
        code = wait(start([sys.executable, "-m", "memgov", *command]), stop)
        return STOPPED if code is None else code
    finally:
        if work:
            try:
                subprocess.run([server, "-k"], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
                time.sleep(1)
            except (OSError, subprocess.TimeoutExpired) as e:
                print(f"could not close Wine: {e}", file=sys.stderr, flush=True)
            shutil.rmtree(work, ignore_errors=True)


def main(argv):
    stop = threading.Event()

    def watch():
        try:
            while os.read(0, 64):
                pass
        finally:
            stop.set()

    threading.Thread(target=watch, daemon=True).start()
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: stop.set())
    root, prefix, *command = argv
    return run(root, prefix, command, stop)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
