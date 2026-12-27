"""Mensajes: se escriben en inglés, así van a los informes, y se traducen solo al mostrarlos."""
import os
import sys

from .es import ES

LANGUAGES = ("en", "es")


def language():
    chosen = os.environ.get("MEMGOV_LANG") or "en"
    if chosen not in LANGUAGES:
        # no vale sys.exit(texto): sale con 1, que en el examen significa que la capa incumple
        print(f"MEMGOV_LANG must be one of {', '.join(LANGUAGES)}, not {chosen!r}", file=sys.stderr)
        sys.exit(2)
    return chosen


class Text(str):
    """Vale como su texto en inglés, pero recuerda de qué plantilla salió para poder traducirse."""

    def __new__(cls, template, /, **args):
        self = super().__new__(cls, template.format(**args))
        self.template, self.args = template, args
        return self


t = Text


def cause(error):
    """El motivo de una excepción, sin perder su traducción como haría str()."""
    return error.args[0] if error.args and isinstance(error.args[0], Text) else str(error)


def show(value):
    """→ el texto en el idioma elegido; lo que no tiene traducción (rutas, nombres, avisos de macOS) sale igual"""
    if isinstance(value, Exception):
        value = cause(value)
    if language() == "en":
        return str(value)
    if isinstance(value, Text):
        return ES.get(value.template, value.template).format(**{k: show(v) if isinstance(v, Text) else v for k, v in value.args.items()})
    return ES.get(value, value)


def tr(template, /, **args):
    return show(Text(template, **args))
