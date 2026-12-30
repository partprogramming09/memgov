import ast
import contextlib
import glob
import io
import json
import os
import string
import unittest
from unittest import mock

from memgov import __main__ as cli
from memgov import release, verdict
from memgov.es import ES
from memgov.text import Text, cause, show, t

CODE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "memgov")
SPANISH = mock.patch.dict(os.environ, {"MEMGOV_LANG": "es"})
ENGLISH = mock.patch.dict(os.environ, {"MEMGOV_LANG": ""})


def calls():
    for path in glob.glob(os.path.join(CODE, "*.py")):
        with open(path, encoding="utf-8") as f:
            for node in ast.walk(ast.parse(f.read())):
                if isinstance(node, (ast.Call, ast.Raise)):
                    yield os.path.basename(path), node


def holes(template):
    return sorted((name, spec) for _, name, spec, _ in string.Formatter().parse(template) if name is not None)


def says_words(node):
    """Un texto escrito a mano, con letras, que no pasa por t ni tr"""
    if isinstance(node, ast.JoinedStr):
        return any(says_words(v) for v in node.values)
    if isinstance(node, ast.BinOp):
        return says_words(node.left) or says_words(node.right)
    if isinstance(node, ast.IfExp):
        return says_words(node.body) or says_words(node.orelse)
    return isinstance(node, ast.Constant) and isinstance(node.value, str) and any(c.isalpha() for c in node.value.replace("--baseline", "").replace("--out", ""))


class TranslationTest(unittest.TestCase):
    def test_every_message_has_its_translation_and_none_is_left_over(self):
        used = {n.args[0].value for _, n in calls() if isinstance(n, ast.Call) and getattr(n.func, "id", "") in ("t", "tr")
                and isinstance(n.args[0], ast.Constant)}
        self.assertEqual(used ^ set(ES), set())
        self.assertEqual({k for k, v in ES.items() if holes(k) != holes(v)}, set())

    def test_no_message_skips_the_translation(self):
        found = []
        for name, node in calls():
            # estos dos hablan con un programa, no con una persona
            if name in ("mcp.py", "session.py"):
                continue
            if isinstance(node, ast.Raise):
                texts = node.exc.args if isinstance(node.exc, ast.Call) else []
            else:
                called = getattr(node.func, "attr", getattr(node.func, "id", ""))
                texts = [k.value for k in node.keywords if k.arg in ("help", "description")] + (node.args if called in ("error", "exit", "print") else [])
            found += [f"{name}:{node.lineno}" for text in texts if says_words(text)]
        # la versión, los dos de sidescreen en sus propias palabras y el aviso de que el idioma pedido no existe
        self.assertEqual(sorted(f.split(":")[0] for f in found), ["__main__.py", "auto.py", "auto.py", "text.py"], found)


class ShowTest(unittest.TestCase):
    def test_both_languages(self):
        votes = verdict.together([(verdict.OK, "a")] * 4 + [(verdict.BROKEN, "b")])[1]
        for value, english, spanish in (
                (votes, "it changes between repetitions: passes 4, breaks 1", "cambia entre repeticiones: cumple 4, incumple 1"),
                ("passes", "passes", "cumple"),  # leído de un informe
                (ValueError(t("invalid value in {field}", field="api")), "invalid value in api", "valor inválido en api"),
                (t("invalid message: {why}", why=t("line {n}: not JSON", n=3)), "invalid message: line 3: not JSON", "mensaje no válido: línea 3: no es JSON"),
                # lo que viene de fuera se deja igual, aunque coincida con un mensaje o lleve llaves
                (t("cannot run {path}", path="passes"), "cannot run passes", "no se puede ejecutar passes"),
                (t("cannot run {path}", path="/a{b}"), "cannot run /a{b}", "no se puede ejecutar /a{b}"),
                (OSError(2, "No such file"), "[Errno 2] No such file", "[Errno 2] No such file")):
            with self.subTest(english):
                with ENGLISH:
                    self.assertEqual(show(value), english)
                with SPANISH:
                    self.assertEqual(show(value), spanish)

    def test_reports_stay_in_english(self):
        with SPANISH:
            v, why = verdict.judge("budget", 256, {"budget": {"hr": 0, "budget_mb": 0, "other_mb": 0, "notice_hr": 0}, "done": {}}, 16384)
            self.assertEqual(json.loads(json.dumps([v, why])), ["breaks", "it gives no memory limit"])
            self.assertIsInstance(cause(ValueError(why)), Text)

    def test_help_and_errors_follow_the_language(self):
        for language, words in ((ENGLISH, ("usage: memgov COMMAND", "no answer")), (SPANISH, ("uso: memgov ORDEN", "sin respuesta"))):
            out = io.StringIO()
            with self.subTest(words), language, contextlib.redirect_stdout(out):
                cli.main(["--help"])
                release.main(["--from-s", "1", "/nowhere.json"])
            for word in words:
                self.assertIn(word, out.getvalue())

    def test_unknown_language_is_a_wrong_option(self):
        with mock.patch.dict(os.environ, {"MEMGOV_LANG": "fr"}), contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as stop:
            cli.main(["doctor"])
        self.assertEqual(stop.exception.code, 2)
        self.assertIn("'fr'", err.getvalue())


if __name__ == "__main__":
    unittest.main()
