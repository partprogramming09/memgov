"""Ficha de una capa: qué es y cómo se lanza."""
import json
import re
from typing import NamedTuple

from .text import t


class ProfileError(Exception):
    pass


class Profile(NamedTuple):
    id: str
    graphics_version: str
    wine_version: str
    launch: list[str]
    api: list[str]
    arch: list[str]
    wrapper: str
    env: dict[str, str] = {}

    def command(self, root, exe):
        return [a.replace("{root}", root) if "{root}" in a else a.replace("{exe}", exe) for a in self.launch]

    def environment(self, root):
        return {k: v.replace("{root}", root) for k, v in self.env.items()}


def _strings(value, allowed=None):
    return (isinstance(value, list) and bool(value) and all(isinstance(v, str) for v in value)
            and (allowed is None or set(value) <= allowed))


CHECKS = {
    "id": lambda v: isinstance(v, str) and re.fullmatch(r"[a-z0-9-]+", v),
    "graphics_version": lambda v: isinstance(v, str) and v,
    "wine_version": lambda v: isinstance(v, str) and v,
    "launch": _strings,
    "api": lambda v: _strings(v, {"d3d11", "d3d12"}),
    "arch": lambda v: _strings(v, {"x86_64", "i386", "aarch64"}),
    "wrapper": lambda v: v in ("yes", "no", "untested"),
    "env": lambda v: isinstance(v, dict) and all(isinstance(x, str) for x in v.values()),
}


def load(text: str) -> Profile:
    try:
        d = json.loads(text)
    except ValueError as e:
        raise ProfileError(t("the card is not JSON: {why}", why=e))
    if not isinstance(d, dict):
        raise ProfileError(t("the card is not an object"))
    for k in d:
        if k not in CHECKS:
            raise ProfileError(t("unknown field: {field}", field=k))
    for k, ok in CHECKS.items():
        if k not in d and k != "env":
            raise ProfileError(t("missing field: {field}", field=k))
        if k in d and not ok(d[k]):
            raise ProfileError(t("invalid value in {field}", field=k))
    if "{exe}" not in d["launch"]:
        raise ProfileError(t("launch must carry {{exe}} as an argument of its own"))
    return Profile(**d)


def read(path) -> Profile:
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except UnicodeDecodeError as e:
        raise ProfileError(t("the card is not JSON: {why}", why=e))
    return load(text)
