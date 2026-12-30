import ast
import os
import re
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
START = os.path.join(HERE, "memgov", "__init__.py")


class OldPythonTest(unittest.TestCase):
    """macOS sigue dando un Python viejo con el nombre `python3`: quien lo use debe saber qué le pasa."""

    def start(self, version):
        code = f"import sys; sys.version_info = {version!r}; exec(open({START!r}, encoding='utf-8').read())"
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)

    def test_an_old_one_is_told_what_it_needs(self):
        for version in ((3, 9, 6), (3, 11, 16)):
            with self.subTest(version):
                r = self.start(version)
                # 1 significaría que la capa incumple
                self.assertEqual((r.returncode, r.stdout), (2, ""))
                self.assertIn("needs Python 3.12 or newer", r.stderr)
                self.assertNotIn("Traceback", r.stderr)

    def test_the_oldest_supported_one_starts(self):
        r = self.start((3, 12, 0))
        self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_an_old_one_can_read_the_file_that_warns_it(self):
        with open(START, encoding="utf-8") as f:
            ast.parse(f.read(), feature_version=(3, 7))

    def test_the_package_asks_for_the_same(self):
        with open(os.path.join(HERE, "pyproject.toml"), encoding="utf-8") as f:
            self.assertEqual(re.search(r'requires-python = "(.*)"', f.read()).group(1), ">=3.12")


if __name__ == "__main__":
    unittest.main()
