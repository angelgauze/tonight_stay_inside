"""The intro scene: data-driven text printed after the main menu.

This component mirrors the pattern used by Menu: it loads its lines from
``data/intro.txt``, emits them through the provided ``write`` callback, and
then prompts the player to press ENTER before the turn loop begins.

It is deliberately lightweight: no RNG, no state, no side effects.  It only
produces UTF-8 output via the writer, making it safe for cross-language
parity when a Java/C++ port is added later.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Tuple

Writer = Callable[[str], None]



def _load_intro(data_dir: Path) -> Tuple[str, ...]:
    """Load and return the intro lines from data/intro.txt."""

    intro_file = data_dir / "intro.txt"
    raw = intro_file.read_text(encoding="utf-8")

    lines: list[str] = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            if lines and lines[-1] != "":
                lines.append("")
            continue
        lines.append(line)

    while lines and lines[0] == "":
        lines.pop(0)

    while lines and lines[-1] == "":
        lines.pop()

    return tuple(lines)


def render_intro(
    write: Writer,
    data_dir: Path,
    prompt_label: str = "press enter to continue",
) -> None:
    """Render the intro scene and wait for Enter.

    Emits every line from ``data/intro.txt`` via *write*, then emits the
    prompt label (without trailing newline) so the caller can read the ENTER
    token and continue.

    The caller (typically ``main.py``) is responsible for reading the ENTER
    token from stdin/script and advancing to the game turn loop.
    """
    for line in _load_intro(data_dir):
        write(line)
    write(prompt_label + " > ")