import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest

from memgov import mcp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# hace de wine y de wineserver: apunta cómo lo llamaron
FAKE = """#!/bin/sh
echo "$(basename "$0") $*" >>"$FAKE_LOG"
case "$*" in
  wineboot*) echo "noise of wine"; [ -z "$FAKE_VANISHES" ] || rm "$(dirname "$0")/wineserver"; [ -z "$FAKE_BREAKS" ] || exit 5; [ -z "$FAKE_HANGS" ] || exec sleep 60; touch "$WINEPREFIX/system.reg";;
  -*) ;;
  *) echo "ERR usage: exam";;
esac
"""


class McpTest(unittest.TestCase):
    """Habla con el servidor de verdad, por sus tuberías, como un agente."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = folder.name
        os.makedirs(os.path.join(self.tmp, "bin"))
        os.mkdir(os.path.join(self.tmp, "temp"))
        for tool in ("wine", "wineserver"):
            with open(os.path.join(self.tmp, "bin", tool), "w") as f:
                f.write(FAKE)
            os.chmod(f.name, 0o755)
        self.log, self.server = os.path.join(self.tmp, "calls"), None

    def start(self, **env):
        self.server = subprocess.Popen([sys.executable, "-m", "memgov", "mcp"], cwd=self.tmp, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       env={**os.environ, "PYTHONPATH": ROOT, "TMPDIR": os.path.join(self.tmp, "temp"), "FAKE_LOG": self.log, "FAKE_HANGS": "", "FAKE_BREAKS": "", "FAKE_VANISHES": "", "MEMGOV_LANG": "es", **env})
        self.addCleanup(self.end)

    def end(self):
        self.server.stdin.close()
        self.server.wait(10)
        self.server.stdout.close()

    def ask(self, method, params=None, number=1):
        self.say(json.dumps({"jsonrpc": "2.0", "id": number, "method": method, "params": params or {}}))
        return self.hear()

    def say(self, line):
        self.server.stdin.write(line.encode() + b"\n")
        self.server.stdin.flush()

    def hear(self):
        return json.loads(self.server.stdout.readline())

    def call(self, name, **arguments):
        r = self.ask("tools/call", {"name": name, "arguments": arguments})["result"]
        return json.loads(r["content"][0]["text"]), r["isError"]

    def leftovers(self, seconds=8):
        until = time.monotonic() + seconds
        while time.monotonic() < until and (left := [n for n in os.listdir(os.path.join(self.tmp, "temp")) if n.startswith("memgov-session")]):
            time.sleep(0.1)
        return left

    def called(self):
        with open(self.log) as f:
            return f.read().splitlines()

    def test_handshake_and_protocol_errors(self):
        self.start()
        for asked, given in (("2025-06-18", "2025-06-18"), ("1999-01-01", mcp.PROTOCOLS[0])):
            r = self.ask("initialize", {"protocolVersion": asked, "capabilities": {}, "clientInfo": {"name": "x", "version": "1"}})["result"]
            self.assertEqual((r["protocolVersion"], r["serverInfo"]["name"]), (given, "memgov"))
        # un aviso no lleva respuesta: la siguiente es la del ping
        self.say('{"jsonrpc":"2.0","method":"notifications/initialized"}')
        self.assertEqual(self.ask("ping", number="p"), {"jsonrpc": "2.0", "id": "p", "result": {}})
        for line, code in (("{no", -32700), ("[]", -32600), ('{"id":1}', -32600), ('{"id":1,"method":"server/discover"}', -32601),
                           ('{"id":1,"method":"tools/call","params":{"name":"rm"}}', -32602), ('{"id":1,"method":"tools/call","params":{"name":"layers","arguments":[1]}}', -32602),
                           ('{"id":1,"method":"tools/call","params":{"name":"layers","arguments":[]}}', -32602), ('{"id":1,"method":"ping","params":[]}', -32602),
                           ('{"id":1,"method":"ping","params":[1]}', -32602)):
            with self.subTest(line):
                self.say(line)
                self.assertEqual(self.hear()["error"]["code"], code)

    def test_lists_tools_and_cards(self):
        self.start()
        tools = {t["name"]: t for t in self.ask("tools/list")["result"]["tools"]}
        self.assertEqual(set(tools), set(mcp.TOOLS))
        for t in tools.values():
            self.assertLessEqual(set(t["inputSchema"]["required"]), set(t["inputSchema"]["properties"]))
        self.assertEqual({n for n, t in tools.items() if t["annotations"]["readOnlyHint"]}, {"layers", "release", "compare", "exam_compare"})
        # sin saber qué mira cada una, un agente eligió otra y dio por buena una capa que incumple
        about = tools["exam"]["inputSchema"]["properties"]["probes"]["description"]
        self.assertIn("offer_texture: Textures the game lends", about)
        self.assertIn("mullion", [c["card"] for c in self.call("layers")[0]["layers"]])

    def test_refuses_with_a_reason_and_opens_nothing(self):
        self.start()
        good = {"card": "mullion", "root": self.tmp}
        for name, a, word in (("exam", {}, "card is missing"), ("exam", {**good, "speed": 1}, "speed: unknown"), ("exam", {**good, "runs": 51}, "from 1 to 50"),
                              ("exam", {**good, "runs": True}, "integer"), ("exam", {**good, "probes": ["x"]}, "must be one of"), ("exam", {**good, "probes": []}, "non-empty"),
                              ("exam", {**good, "card": "nope"}, "card:"), ("exam", {**good, "root": "/nope"}, "does not exist"), ("exam", {**good, "root": "/"}, "cannot be run"),
                              ("exam", {**good, "baseline": "/nope"}, "baseline:"), ("exam", {**good, "out": "/dev/null/x"}, "out:"), ("observe", {**good, "exe": "/nope.exe"}, "exe:"),
                              ("observe", {**good, "exe": "--launch=x"}, "exe:"), ("observe", {**good, "exe": sys.executable, "prefix": self.tmp}, "prefix:"),
                              ("release", {"reports": ["/nope"], "from_s": 1}, "reports:"), ("release", {"reports": ["x"], "from_s": -1}, "from_s"), ("job", {"job": "9"}, "there is no 9")):
            with self.subTest(word, tool=name):
                said, bad = self.call(name, **a)
                self.assertTrue(bad)
                self.assertIn(word, said["meaning"])
        out = os.path.join(self.tmp, "new")
        for name, a in (("exam", {"baseline": "/nope"}), ("observe", {"exe": "/nope.exe"})):
            self.assertTrue(self.call(name, **good, **a, out=out)[1])
        self.assertEqual((os.path.exists(self.log), os.path.exists(out)), (False, False))

    def test_measures_in_a_prefix_of_its_own_and_deletes_it(self):
        self.start(WINEPREFIX="/somebody/elses")
        said, bad = self.call("doctor", card="mullion", root=self.tmp, wait_s=40)
        self.assertEqual((said["state"], bad), ("finished", False), said)
        self.assertIn("WINEPREFIX already created", said["output"])
        self.assertNotIn("noise", said["output"])
        self.assertEqual(self.leftovers(), [])
        self.assertEqual((self.called()[0], self.called()[-1]), ("wine wineboot -u", "wineserver -k"))

    def test_a_wine_that_does_not_start_shows_its_own_words(self):
        self.start(FAKE_BREAKS="1")
        said, bad = self.call("exam", card="mullion", root=self.tmp, wait_s=40)
        self.assertEqual((said["exit_code"], bad), (2, True), said)
        self.assertIn("noise of wine", said["output"])
        self.assertEqual(self.leftovers(), [])

    def test_cleans_up_even_if_wine_cannot_be_closed(self):
        self.start(FAKE_VANISHES="1")
        said, bad = self.call("doctor", card="mullion", root=self.tmp, wait_s=40)
        self.assertEqual((said["state"], bad, self.leftovers(2)), ("failed", True, []), said)

    def test_one_at_a_time_and_stop_cleans_up(self):
        self.start(FAKE_HANGS="1")
        said, _ = self.call("doctor", card="mullion", root=self.tmp, wait_s=0)
        self.assertEqual(said["state"], "running")
        again, bad = self.call("exam", card="mullion", root=self.tmp, wait_s=0)
        self.assertTrue(bad)
        self.assertIn("still measuring", again["meaning"])
        # mientras uno espera, los demás siguen teniendo respuesta
        self.say('{"id":"slow","method":"tools/call","params":{"name":"job","arguments":{"job":"1","wait_s":30}}}')
        self.assertEqual(self.ask("ping", number="p")["id"], "p")
        self.say('{"id":"stop","method":"tools/call","params":{"name":"job","arguments":{"job":"1","stop":true}}}')
        for r in (self.hear(), self.hear()):
            self.assertEqual(json.loads(r["result"]["content"][0]["text"])["state"], "stopped")
        self.assertEqual((self.leftovers(), self.called()[-1]), ([], "wineserver -k"))

    def test_cleans_up_even_if_the_agent_dies(self):
        self.start(FAKE_HANGS="1")
        self.call("doctor", card="mullion", root=self.tmp, wait_s=1)
        self.server.send_signal(signal.SIGKILL)
        self.assertEqual((self.leftovers(), self.called()[-1]), ([], "wineserver -k"))


class AnswerTest(unittest.TestCase):
    def test_a_failure_of_memgov_never_accuses_the_layer(self):
        done = "  destroy11 1/5: passes · x\nresult\n  report: /a b/r.json\n"
        for kind, code, said, state, word in (("exam", 1, done, "finished", "breaks a promise"), ("exam", 1, "Traceback", "failed", "says nothing"),
                                              ("baseline", 1, done + "against the baseline:\n  WORSE: destroy11\n", "finished", "got worse"), ("baseline", 1, done + "Traceback", "failed", "says nothing"), ("baseline", 1, "Traceback", "failed", "says nothing"),
                                              ("exam", -9, done, "failed", "says nothing"), ("exam", 2, "usage", "finished", "refused"),
                                              ("doctor", 1, "not ready to measure yet", "finished", "missing"), ("doctor", 1, "Traceback", "failed", "says nothing"),
                                              ("release", 1, "Traceback", "failed", "says nothing"), ("release", 3, "x: no answer", "finished", "no answer")):
            with self.subTest(kind, code=code, said=said):
                r = mcp.answer(kind, code, said)
                self.assertEqual(r["state"], state)
                self.assertIn(word, r["meaning"])
        noise = "\n".join(["noise"] * 500) + "\nthe reason"
        self.assertNotIn("noise", mcp.answer("observe", 0, done, noise)["output"])
        for code, state in ((2, "finished"), (1, "failed")):
            r = mcp.answer("observe", code, "", noise)
            self.assertEqual((r["state"], r["output"].splitlines()[-1], r["output"].count("noise")), (state, "the reason", 19))
        r = mcp.answer("exam", 0, done)
        self.assertEqual((r["report"], "1/5" in r["output"]), ("/a b/r.json", False))


if __name__ == "__main__":
    unittest.main()
