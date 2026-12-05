"""Semantic terminal styling.

Colour is a presentation-only side channel: it never reaches game state, the
RNG, or scripted/parity output. The renderer asks for a role, not a colour, so
the palette stays in one place. See ``docs/spec/rendering.md``.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

Role = Literal[
    "title",
    "heading",
    "prompt",
    "error",
    "success",
    "warning",
    "danger",
    "muted",
    "player",
    "neighbor",
    "item",
    "room",
]

RESET = "\x1b[0m"

# Hand-written 8/16-colour SGR sequences. No 256-colour or truecolour, so the
# same bytes work in every terminal the game targets.
CODES: Mapping[Role, str] = MappingProxyType(
    {
        "title": "\x1b[1;36m",
        "heading": "\x1b[1m",
        "prompt": "\x1b[36m",
        "error": "\x1b[31m",
        "success": "\x1b[32m",
        "warning": "\x1b[33m",
        "danger": "\x1b[1;31m",
        "muted": "\x1b[2m",
        "player": "\x1b[1;36m",
        "neighbor": "\x1b[1;31m",
        "item": "\x1b[33m",
        "room": "\x1b[1;37m",
    }
)


@dataclass(frozen=True)
class Styler:
    """Wrap text in ANSI escapes when colour is enabled."""

    enabled: bool = False

    def paint(self, role: Role, text: str) -> str:
        if not self.enabled or not text:
            return text
        return CODES[role] + text + RESET


PLAIN = Styler(False)
COLOR = Styler(True)


def color_enabled(
    *,
    no_color: bool = False,
    script: str | None = None,
    dump_sounds: bool = False,
    dump_fsm: bool = False,
    env: Mapping[str, str] | None = None,
    is_tty: bool | None = None,
) -> bool:
    """Return whether interactive colour should be emitted.

    Colour is deliberately conservative: scripts, dumps, pipes, ``NO_COLOR``,
    ``TERM=dumb``, and ``--no-color`` all produce plain text. ``--no-color``
    wins over every other condition.
    """

    if no_color:
        return False
    if script is not None or dump_sounds or dump_fsm:
        return False

    environment = os.environ if env is None else env
    if environment.get("NO_COLOR", "") != "":
        return False
    if environment.get("TERM") == "dumb":
        return False

    if is_tty is None:
        is_tty = sys.stdout.isatty()
    return is_tty
