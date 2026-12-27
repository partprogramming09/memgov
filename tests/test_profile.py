import json
import unittest

from memgov.profile import ProfileError, load

GOOD = {"id": "x", "graphics_version": "1", "wine_version": "2", "launch": ["{root}/bin/wine", "{exe}"],
        "api": ["d3d11"], "arch": ["x86_64"], "wrapper": "yes"}


class ProfileTest(unittest.TestCase):
    def test_fills_launch_without_a_shell(self):
        p = load(json.dumps(GOOD))
        self.assertEqual(p.command("/a b", "/g/$(x).exe"), ["/a b/bin/wine", "/g/$(x).exe"])

    def test_environment_may_name_folders_of_the_layer(self):
        p = load(json.dumps({**GOOD, "env": {"DLLS": "{root}/a:{root}/b", "N": "1"}}))
        self.assertEqual(p.environment("/x y"), {"DLLS": "/x y/a:/x y/b", "N": "1"})
        self.assertEqual(load(json.dumps(GOOD)).environment("/x"), {})

    def test_rejects_and_names_the_field(self):
        cases = [
            ({"launch": None}, "launch"), ({"launch": "wine {exe}"}, "launch"), ({"launch": ["wine"]}, "exe"),
            ({"extra": 1}, "extra"), ({"wrapper": "maybe"}, "wrapper"), ({"env": {"A": 1}}, "env"),
            ({"api": ["metal"]}, "api"), ({"arch": []}, "arch"), ({"id": "../x"}, "id"),
        ]
        for change, field in cases:
            d = {k: v for k, v in {**GOOD, **change}.items() if v is not None}
            with self.subTest(change), self.assertRaisesRegex(ProfileError, field):
                load(json.dumps(d))

    def test_rejects_non_objects(self):
        for text in ("", "[]", "{"):
            with self.subTest(text), self.assertRaises(ProfileError):
                load(text)


if __name__ == "__main__":
    unittest.main()
