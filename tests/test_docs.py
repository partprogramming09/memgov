import json
import os
import re
import unittest

from memgov import judge, observe, verdict
from memgov.__main__ import COMMANDS
from memgov.mcp import TOOLS
from memgov.judge import Sample
from memgov.profile import CHECKS, Profile, ProfileError, load

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


class DocsTest(unittest.TestCase):
    def test_report_guide_names_every_field_and_verdict(self):
        memory = ('{"gone":1,"gone_bytes":1048576,"made":2,"made_bytes":2097152,"unsized":0,"untagged":0,"offered":0,"reclaimed":0,"evicted":0,"resident":0}')
        frames = ",".join(str(1000 + i * 10 + (50 if i > 80 else 0)) for i in range(100))
        trace = ('{"v":1,"t":"start","qpc":1000,"freq":1000,"unix_ms":0}\n{"v":1,"t":"tick","frames":[' + frames
                 + '],"budget_queries":0,"lowered":null,"dropped":0,"memory":' + memory + '}\n')
        report = observe.summarize(Profile("x", "1", "1", ["{exe}"], ["d3d11"], ["x86_64"], "yes"), "x.exe", trace,
                                   [Sample(t * 50.0, 0, 0, 1, 5) for t in range(60)], "exit", 0, 60, None)
        self.assertEqual((report["status"], len(report["stutters"])), ("measured", 1))
        fields = {*report, "reason", *report["graphics"], *report["stutters"][0], *(f for s in verdict.FIELDS.values() for f in s),
                  "memgov", "wine_reported", "mac", "macos", "chip", "ram_mb", "battery", "swap_used_mb", "pressure", "size_mb", "runs", "seed", "interrupted",
                  "arch", "probes", "answers", "repeat", "steps", "mb", "at_s", "restless"}
        words = {*fields, *verdict.PROBES, *verdict.RANK, verdict.UNKNOWN, verdict.WINE, verdict.GRAPHICS,
                 judge.COINCIDES, judge.APART, judge.UNSURE, "measured", "not measured", "error"}
        guide = read("docs/guides/report-format.md")
        self.assertEqual({w for w in words if f"`{w}`" not in guide}, set())

    def test_card_schema_says_what_memgov_accepts(self):
        schema = json.loads(read("docs/guides/layer-card.v1.schema.json"))
        fields = schema["properties"]
        self.assertEqual((set(fields), set(CHECKS) - set(schema["required"])), (set(CHECKS), {"env"}))
        cards = [json.loads(read(f"layers/{name}")) for name in os.listdir(os.path.join(ROOT, "layers"))]
        for card in cards:
            self.assertEqual(set(card) - set(fields), set())
            self.assertRegex(card["id"], fields["id"]["pattern"])
        accepts = lambda **change: load(json.dumps({**cards[0], **change}))
        for name, values, many in (("api", fields["api"]["items"]["enum"], True), ("arch", fields["arch"]["items"]["enum"], True), ("wrapper", fields["wrapper"]["enum"], False)):
            for value in values:
                accepts(**{name: [value] if many else value})
            with self.subTest(name), self.assertRaises(ProfileError):
                accepts(**{name: ["other"] if many else "other"})

    def test_readme_names_every_command(self):
        self.assertEqual({c for c in COMMANDS if f"memgov {c}" not in read("README.md")}, set())

    def test_agent_guide_names_every_tool(self):
        self.assertEqual({n for n in TOOLS if f"`{n}`" not in read("docs/guides/use-from-an-agent.md")}, set())

    def test_links_open(self):
        for page in ("README.md", "ARCHITECTURE.md", "CONTRIBUTING.md", "docs/guides/use-in-your-project.md", "docs/guides/use-from-an-agent.md", "docs/guides/report-format.md"):
            for link in re.findall(r"\]\((?!https?:|#)([^)#]+)", read(page)):
                with self.subTest(page=page, link=link):
                    self.assertTrue(os.path.exists(os.path.join(ROOT, os.path.dirname(page), link)))

    def test_public_pages_name_only_files_that_are_published(self):
        for page in ("README.md", "ARCHITECTURE.md", "CONTRIBUTING.md", "CHANGELOG.md", "docs/guides/use-in-your-project.md", "docs/guides/use-from-an-agent.md", "docs/guides/report-format.md"):
            for path in re.findall(r"(?<![\w/.])((?:tools|probes|examples|layers|routes|memgov|wrapper)/[\w./-]+\.(?:py|sh|cpp|json))", read(page)):
                with self.subTest(page=page, path=path):
                    self.assertFalse(path.startswith("tools/"), "tools/ no va en la copia pública")
                    self.assertTrue(os.path.exists(os.path.join(ROOT, path)))


if __name__ == "__main__":
    unittest.main()
