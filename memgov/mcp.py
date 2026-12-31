"""Servidor MCP por la entrada y la salida estándar: las mismas órdenes, para un agente de IA.

No mide ni juzga: lanza la orden de siempre y devuelve lo que dice, así una persona y un agente ven lo mismo.
Sus textos van solo en inglés porque los lee un programa.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time

from . import VERSION
from .profile import ProfileError, read
from .observe import writable
from .text import tr
from .exam import PLAIN
from .verdict import GROUPS, MODES, PROBES, NotComparable, diff as diff_exams, gate as gate_exams

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARDS = os.path.join(HERE, "layers")
# las que usan el saludo «initialize»; un cliente más nuevo recurre a él cuando no conocemos el suyo
PROTOCOLS = ("2025-11-25", "2025-06-18", "2024-11-05")
# varios clientes cortan una llamada al minuto
MAX_WAIT_S = 50

INSTRUCTIONS = """memgov measures, from outside the process, whether a layer that runs Windows games on a Mac gives memory back, and whether a game's stutters coincide with swap.

Order: layers → doctor → exam (no game needed) → observe (a game) → release or compare (reports of observe).
Measurements take minutes and run in the background, one at a time: when the answer says "running", call job until it says otherwise.

When you report a result:
- "breaks" = the layer breaks a promise documented by Microsoft. "improvable" = legal, but it keeps the memory: do not call it a bug.
- "inconclusive" is neither good nor bad: say so and repeat it. Fewer than 3 runs is only a hint.
- "coincides" does not prove that swap caused the stutter.
- Do not load the Mac meanwhile: builds and other games change the result.

observe opens a real program and puts a dxgi.dll next to it while it runs. Ask the user before measuring a game, and never use it with games that have anti-cheat: it can cost them the account."""


class Refused(Exception):
    """Lo pedido no vale; el agente recibe el motivo y puede corregirlo."""


def text(about, **more):
    return {"type": "string", "description": about, **more}


def whole(about, low, high):
    return {"type": "integer", "description": about, "minimum": low, "maximum": high}


def many(about, **item):
    return {"type": "array", "description": about, "items": {"type": "string", **item}, "minItems": 1}


LAYER = {"card": text("name of a card that layers lists, such as \"mullion\", or path of your own card"),
         "root": text("folder where the layer is installed: it holds bin/wine and bin/wineserver")}
OUT = text("folder for the report; by default, memgov's own results folder")
WAIT = whole("seconds to wait for the end before answering \"running\"", 0, MAX_WAIT_S)

# el último dato dice si solo lee: muchos agentes no piden permiso para esas, y doctor abre el programa que haya en root
TOOLS = {
    "layers": ("Lists the cards of the layers memgov knows. A card says how a layer launches a program, not where it is installed: ask the user for that folder.", {}, (), True),
    "doctor": ("Says whether this Mac is ready to measure with a layer, and what is missing. Takes about 20 s.", {**LAYER, "wait_s": WAIT}, ("card", "root"), False),
    "exam": ("Examines a layer without any game: does it give back the memory a game releases, and does it tell the truth about its content? "
             "Use mode='deterministic' or 'quick' for fast checks, 'daily' (3 runs) for day-to-day, or 'precise' (5 runs).",
             {**LAYER, "probes": many("only these; without it, all the ones the layer can run. " + "; ".join(f"{n}: {PLAIN[n]}" for n in PROBES), enum=list(PROBES)),
              "mode": text("execution mode", enum=list(MODES)),
              "group": many("only probes in these areas", enum=list(GROUPS)),
              "dx": text("only probes for this Direct3D version", enum=["11", "12"]),
              "arch": text("kind of program; i386 examines the 32-bit part and aarch64 the ARM64 one, if the card lists them", enum=["x86_64", "i386", "aarch64"]),
              "runs": whole("repetitions of each probe", 1, 50),
              "size_mb": whole("allocation size in MB per probe (default 256)", 32, 2048),
              "seed": whole("seed for reproducible test data", 0, 1000000000),
              "timeout": whole("seconds before cutting off a stuck probe (default 90)", 10, 1800),
              "baseline": text("path of an earlier report of this same Mac and layer: tells only whether something got worse since"),
              "allow_diff": {"type": "boolean", "description": "allow minor version/macOS/RAM differences when comparing against baseline"},
              "under_pressure": {"type": "boolean", "description": "hold bounded RAM pressure in the background to test whether the layer releases reserves"},
              "out": OUT, "wait_s": WAIT}, ("card", "root"), False),
    "observe": ("Opens a game and says whether its stutters coincide with reads from swap, and how much graphics memory it creates and destroys. Somebody has to play meanwhile. "
                "Ask the user first; never with anti-cheat games.",
                {**LAYER, "exe": text("path of the .exe"), "args": many("arguments of the game"), "seconds": whole("how long to measure before closing the game, 600 by default", 5, 7200),
                 "limit_mb": whole("the game is told there is only this much video memory", 256, 65536),
                 "prefix": text("Wine prefix where the game is installed, only if the user names it; without it, a temporary one is used and deleted"), "out": OUT, "wait_s": WAIT},
                ("card", "root", "exe"), False),
    "job": ("Says how a measurement is going, or gives its result. With stop, cancels it and cleans up.",
            {"job": text("the number that exam, observe or doctor gave"), "wait_s": WAIT, "stop": {"type": "boolean", "description": "cancel it"}}, ("job",), False),
    "release": ("From reports of observe: did the game release graphics memory while it was played?",
                {"reports": many("paths of the reports"), "from_s": {"type": "number", "description": "second when loading ends: what is destroyed while loading says nothing about playing", "minimum": 0}},
                ("reports", "from_s"), True),
    "compare": ("From reports of observe of the same game: compares base vs limited (--limit-mb), or before vs after (two builds/layers).",
                {"base": many("reports without limit_mb"), "limited": many("reports with limit_mb"),
                 "before": many("reports of version A"), "after": many("reports of version B")}, (), True),
    "exam_compare": ("Compares two saved exam reports and lists verdict changes without running any probe.",
                     {"baseline": text("path of the earlier exam report"), "current": text("path of the newer exam report"),
                      "allow_diff": {"type": "boolean", "description": "allow minor macOS/memgov/layer differences as notes"}},
                     ("baseline", "current"), True),
}

MEANINGS = {
    "doctor": {0: "ready to measure", 1: "not ready: something is missing", 2: "the layer could not start: see output"},
    "exam": {0: "none of the probes that ran breaks a promise; it says nothing about the others", 1: "something breaks a promise", 2: "refused: see output", 3: "something is inconclusive: repeat it"},
    "baseline": {0: "nothing got worse", 1: "something got worse than the baseline", 2: "refused, or the baseline is not comparable: see output",
                 3: "something could not be compared: repeat it"},
    "observe": {0: "measured", 2: "refused: see output", 3: "not measured: see output"},
    "release": {0: "answered", 2: "refused: see output", 3: "at least one report gives no answer"},
    "compare": {0: "answered", 2: "refused, or the reports are not comparable: see output"},
}
# lo que cada orden dice al llegar a su final: sin eso, un 1 es un fallo de memgov y no de la capa
ENDINGS = {"doctor": r"^(not )?ready to measure", "exam": r"^  report: ", "baseline": r"^against the baseline:\n(.*\n)*  (WORSE|inconclusive|nothing got worse)", "observe": r"^  report: "}
PROGRESS = re.compile(r"^  \w+ \d+/\d+: ")

TYPES = {"string": lambda v: isinstance(v, str) and v.strip() and "\0" not in v, "boolean": lambda v: isinstance(v, bool),
         "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
         "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e9, "array": lambda v: isinstance(v, list) and v}


def check(name, value, rule):
    if not TYPES[rule["type"]](value):
        raise Refused(f"{name}: expected a non-empty {rule['type']}")
    if value not in rule.get("enum", [value]):
        raise Refused(f"{name}: must be one of {', '.join(rule['enum'])}")
    if not rule.get("minimum", 0) <= (value if "minimum" in rule else 0) <= rule.get("maximum", 1e9):
        raise Refused(f"{name}: goes from {rule['minimum']} to {rule.get('maximum', 'any')}")
    for item in value if rule["type"] == "array" else ():
        check(name, item, rule["items"])


def path(value):
    return os.path.abspath(os.path.expanduser(value))


def existing(name, value, kind=os.path.isfile):
    if not kind(path(value)):
        raise Refused(f"{name}: {path(value)} does not exist")
    return path(value)


def card(value):
    known = os.path.join(CARDS, value + ".json")
    found = known if re.fullmatch(r"[a-z0-9-]+", value) and os.path.isfile(known) else path(value)
    try:
        read(found)
    except (OSError, ProfileError) as e:
        raise Refused(f"card: {e}")
    return found


def layer(a):
    root = existing("root", a["root"], os.path.isdir)
    for tool in ("wine", "wineserver"):
        if not os.access(os.path.join(root, "bin", tool), os.X_OK):
            raise Refused(f"root: {root}/bin/{tool} cannot be run")
    return [f"--target={card(a['card'])}", f"--root={root}"], root


def out_folder(a, default):
    folder = path(a["out"]) if "out" in a else os.path.join(HERE, default)
    try:
        writable(folder)
    except OSError as e:
        raise Refused(f"out: {e}")
    return f"--out={folder}"


def answer(kind, code, said, errors=""):
    """→ lo que ve el agente cuando la orden ya terminó; los errores, donde también escriben Wine y el juego, solo si hacen falta"""
    ended = re.search(ENDINGS.get(kind, ""), said, re.M)
    known = code in MEANINGS[kind] and (ended or code == 2)
    lines = [line for line in said.splitlines() if not PROGRESS.match(line)] if known else said.splitlines()[-20:]
    if not known or code == 2:
        lines += errors.splitlines()[-20:]
    result = {"state": "finished" if known else "failed", "exit_code": code,
              "meaning": MEANINGS[kind][code] if known else "memgov itself failed: this says nothing about the layer or the game", "output": "\n".join(lines)}
    report = re.findall(r"^  report: (.+)$", said, re.M)
    return {**result, "report": report[-1]} if report else result


def environment():
    # el agente puede arrancarlo desde cualquier carpeta, sin memgov instalado
    return {**os.environ, "MEMGOV_LANG": "en", "PYTHONPATH": os.pathsep.join(filter(None, (HERE, os.environ.get("PYTHONPATH")))), "PYTHONUTF8": "1"}


def tail(file, most=1 << 20):
    # pread: quien escribe comparte la posición del archivo, y moverla estropearía su registro
    return os.pread(file.fileno(), most, max(0, os.fstat(file.fileno()).st_size - most)).decode("utf-8", "replace")


class Job:
    def __init__(self, kind, root, prefix, command):
        self.kind, self.started, self.stopped = kind, time.monotonic(), False
        self.log, self.errors = tempfile.TemporaryFile(), tempfile.TemporaryFile()
        # en su propio grupo: si el agente se cierra, esta termina de limpiar
        self.process = subprocess.Popen([sys.executable, "-m", "memgov.session", root, prefix, *command], env=environment(), cwd=HERE,
                                        stdin=subprocess.PIPE, stdout=self.log, stderr=self.errors, start_new_session=True)

    def running(self):
        return self.process.poll() is None

    def stop(self):
        if self.running():
            self.stopped = True
            self.process.stdin.close()

    def look(self, seconds):
        try:
            self.process.wait(seconds)
        except subprocess.TimeoutExpired:
            pass
        said = tail(self.log)
        if self.running():
            return {"state": "stopping" if self.stopped else "running", "elapsed_s": round(time.monotonic() - self.started), "last": said.splitlines()[-3:]}
        if self.stopped:
            return {"state": "stopped", "meaning": "cancelled: do not use its verdicts", "output": "\n".join(said.splitlines()[-5:])}
        return answer(self.kind, self.process.returncode, said, tail(self.errors))


class Server:
    def __init__(self, send):
        self.send, self.jobs, self.lock = send, {}, threading.Lock()

    def measure(self, kind, a, command, root, prefix=""):
        with self.lock:
            busy = [n for n, j in self.jobs.items() if j.running()]
            if busy:
                raise Refused(f"job {busy[0]} is still measuring, and two at once would spoil each other: wait for it or stop it with job")
            number = str(len(self.jobs) + 1)
            self.jobs[number] = Job(kind, root, prefix, command)
        return self.job({"job": number, "wait_s": a.get("wait_s", 30)})

    def layers(self, a):
        found = []
        for file in sorted(glob.glob(os.path.join(CARDS, "*.json"))):
            p = read(file)
            found.append({"card": p.id, "graphics": p.graphics_version, "wine": p.wine_version, "api": p.api, "arch": p.arch, "path": file})
        return {"layers": found, "note": "the versions are what the card says; copy a card and change it for another build"}

    def doctor(self, a):
        options, root = layer(a)
        return self.measure("doctor", a, ["doctor", *options], root)

    def exam(self, a):
        options, root = layer(a)
        options += [f"--probe={p}" for p in a.get("probes", ())]
        if "mode" in a:
            options.append(f"--mode={a['mode']}")
        options += [f"--group={g}" for g in a.get("group", ())]
        if "dx" in a:
            options.append(f"--dx={a['dx']}")
        if "runs" in a:
            options.append(f"--runs={a['runs']}")
        elif "mode" not in a:
            options.append("--runs=5")
        if "size_mb" in a:
            options.append(f"--size-mb={a['size_mb']}")
        if "seed" in a:
            options.append(f"--seed={a['seed']}")
        if "timeout" in a:
            options.append(f"--timeout={a['timeout']}")
        if "arch" in a:
            options.append(f"--arch={a['arch']}")
        if "baseline" in a:
            options.append(f"--baseline={existing('baseline', a['baseline'])}")
        if a.get("allow_diff"):
            options.append("--allow-diff")
        if a.get("under_pressure"):
            options.append("--under-pressure")
        options.append(out_folder(a, "results/exam"))
        return self.measure("baseline" if "baseline" in a else "exam", a, ["exam", *options], root)

    def observe(self, a):
        options, root = layer(a)
        exe = existing("exe", a["exe"])
        options += [f"--timeout={a.get('seconds', 600)}"] + ([f"--limit-mb={a['limit_mb']}"] if "limit_mb" in a else [])
        prefix = existing("prefix", os.path.join(a["prefix"], "system.reg")) if "prefix" in a else ""
        return self.measure("observe", a, ["observe", *options, out_folder(a, "results"), exe, *a.get("args", ())], root, os.path.dirname(prefix))

    def job(self, a):
        if a["job"] not in self.jobs:
            raise Refused(f"job: there is no {a['job']}")
        job = self.jobs[a["job"]]
        if a.get("stop"):
            job.stop()
        return {"job": a["job"], **job.look(a.get("wait_s", 30))}

    def read(self, kind, command):
        r = subprocess.run([sys.executable, "-m", "memgov", kind, *command], env=environment(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=MAX_WAIT_S)
        return answer(kind, r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace"))

    def release(self, a):
        return self.read("release", [f"--from-s={a['from_s']}", *(existing("reports", r) for r in a["reports"])])

    def compare(self, a):
        has_limit = "base" in a or "limited" in a
        has_builds = "before" in a or "after" in a
        if has_limit and has_builds:
            raise Refused("use either base+limited or before+after, not both")
        if has_builds:
            if "before" not in a or "after" not in a:
                raise Refused("before and after are both required")
            return self.read("compare", ["--before", *(existing("before", r) for r in a["before"]), "--after", *(existing("after", r) for r in a["after"])])
        if "base" not in a or "limited" not in a:
            raise Refused("base and limited are both required")
        return self.read("compare", ["--base", *(existing("base", r) for r in a["base"]), "--limited", *(existing("limited", r) for r in a["limited"])])

    def exam_compare(self, a):
        base_path = existing("baseline", a["baseline"])
        curr_path = existing("current", a["current"])
        try:
            with open(base_path, encoding="utf-8") as f:
                base_rep = json.load(f)
            with open(curr_path, encoding="utf-8") as f:
                curr_rep = json.load(f)
            rows, notes = diff_exams(base_rep, curr_rep, allow_diff=bool(a.get("allow_diff")))
        except (OSError, ValueError, NotComparable) as e:
            raise Refused(str(e))
        code, worse, unclear = gate_exams(rows)
        changes = [{"probe": p, "was": b, "now": n} for p, b, n in rows if b != n]
        return {"state": "finished", "exit_code": code, "worse": worse, "unclear": unclear,
                "changes": changes, "notes": [str(n) for n in notes]}

    def call(self, name, a):
        properties, required = TOOLS[name][1:3]
        try:
            for key in required:
                if key not in a:
                    raise Refused(f"{key} is missing")
            for key, value in a.items():
                if key not in properties:
                    raise Refused(f"{key}: unknown; the ones it takes are {', '.join(properties) or 'none'}")
                check(key, value, properties[key])
            result = getattr(self, name)(a)
            bad = result.get("state") == "failed" or result.get("exit_code") == 2
        except (Refused, OSError, subprocess.TimeoutExpired) as e:
            result, bad = {"state": "refused", "meaning": str(e)}, True
        return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=1)}], "isError": bad}

    def reply(self, method, params):
        """→ el resultado, o (código, motivo) si es un error del protocolo"""
        if method == "initialize":
            asked = params.get("protocolVersion")
            return {"protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0], "capabilities": {"tools": {}},
                    "serverInfo": {"name": "memgov", "version": VERSION}, "instructions": INSTRUCTIONS}
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": [{"name": n, "description": about, "inputSchema": {"type": "object", "properties": p, "required": list(need), "additionalProperties": False},
                               "annotations": {"readOnlyHint": only_reads, "openWorldHint": False}} for n, (about, p, need, only_reads) in TOOLS.items()]}
        if method == "tools/call":
            name, a = params.get("name"), params.get("arguments", {})
            if not isinstance(name, str) or name not in TOOLS:
                return -32602, f"unknown tool: {name}"
            return self.call(name, a) if isinstance(a, dict) else (-32602, "arguments must be an object")
        return -32601, f"unknown method: {method}"

    def handle(self, message):
        number = message["id"]
        params = message.get("params", {})
        try:
            result = self.reply(message["method"], params) if isinstance(params, dict) else (-32602, "params must be an object")
        except Exception as e:  # una petición que rompe algo no puede dejar al agente esperando para siempre
            result = -32603, f"{type(e).__name__}: {e}"
        self.send({"jsonrpc": "2.0", "id": number, **({"error": {"code": result[0], "message": result[1]}} if isinstance(result, tuple) else {"result": result})})

    def close(self):
        with self.lock:
            for job in self.jobs.values():
                job.stop()


def serve(lines, send):
    server = Server(send)
    try:
        for line in lines:
            if not line.strip():
                continue
            try:
                message = json.loads(line)
            except ValueError:
                send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not JSON"}})
                continue
            if not isinstance(message, dict) or not isinstance(message.get("method"), str):
                send({"jsonrpc": "2.0", "id": message.get("id") if isinstance(message, dict) else None, "error": {"code": -32600, "message": "not a request"}})
            elif "id" in message:
                # en otro hilo: una espera de un minuto no puede dejar sin contestar un ping ni una cancelación
                threading.Thread(target=server.handle, args=(message,), daemon=True).start()
    finally:
        server.close()


def main(argv=None):
    argparse.ArgumentParser(prog="memgov.mcp", description=tr("Lets an AI agent use memgov: a local MCP server. The agent starts it, not you; see docs/guides/use-from-an-agent.md.")).parse_args(argv)
    lock = threading.Lock()

    def send(message):
        with lock:
            try:
                sys.stdout.buffer.write(json.dumps(message, ensure_ascii=False).encode("utf-8", "replace") + b"\n")
                sys.stdout.buffer.flush()
            except (BrokenPipeError, ValueError):
                pass

    serve(sys.stdin.buffer, send)
    return 0


if __name__ == "__main__":
    sys.exit(main())
