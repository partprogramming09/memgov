import contextlib
import io
import unittest
from unittest import mock

from memgov import __main__ as cli


class CliTest(unittest.TestCase):
    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(list(args))
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue()

    def test_every_command_has_its_own_help(self):
        for name in cli.COMMANDS:
            with self.subTest(name):
                code, out, _ = self.run_main(name, "--help")
                self.assertEqual(code, 0)
                self.assertIn(f"memgov.{name}", out)

    def test_passes_arguments_and_exit_code(self):
        with mock.patch("memgov.release.main", return_value=3) as release:
            self.assertEqual(self.run_main("release", "--from-s", "20", "x.json")[0], 3)
        release.assert_called_once_with(["--from-s", "20", "x.json"])

    def test_no_command_or_unknown(self):
        self.assertEqual(self.run_main("--help")[0], 0)
        self.assertEqual(self.run_main("--version")[0], 0)
        for args in ((), ("examine",)):
            with self.subTest(args):
                code, out, err = self.run_main(*args)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("observe", err)


if __name__ == "__main__":
    unittest.main()
