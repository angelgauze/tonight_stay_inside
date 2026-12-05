"""The intro scene: data-driven text printed after the main menu.

This component mirrors the pattern used by Menu: it loads its lines from
``data/intro.txt`` and its prompt label from ``data/prompts.txt``, emits the
text through the provided ``write`` callback, and then reads exactly one ENTER
before the turn loop begins.

It is deliberately lightweight: no RNG, no state, no side effects.  It only
produces UTF-8 output via the writer, making it safe for cross-language
parity when a Java/C++ port is added later.
"""

from __future__ import annotations

from pathlib import Path
from typing import Tuple

from tsi.prompt import Prompt, Reader, Writer, load_prompts
from tsi.style import PLAIN, Styler


def _load_intro(data_dir: Path) -> Tuple[str, ...]:
    """Load and return the intro lines from data/intro.txt.

    Comment lines are skipped. Blank lines separate paragraphs and collapse to
    a single empty entry, matching the rendering contract in
    ``docs/spec/menu.md``.
    """

    intro_file = data_dir / "intro.txt"
    raw = intro_file.read_text(encoding="utf-8")

    lines: list[str] = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            if lines and lines[-1] != "":
                lines.append("")
            continue
        if stripped.startswith("#"):
            continue
        lines.append(line)

    while lines and lines[0] == "":
        lines.pop(0)

    while lines and lines[-1] == "":
        lines.pop()

    return tuple(lines)


def render_intro(
    write: Writer,
    read: Reader,
    data_dir: Path,
    echo: bool = True,
    styler: Styler = PLAIN,
) -> str | None:
    """Render the intro scene and read exactly one ENTER.

    Emits every line from ``data/intro.txt`` as its own newline-terminated
    line, then writes the ``intro`` prompt label from ``data/prompts.txt``
    (without a trailing newline) and reads one line. Returns the token, which
    is ``None`` at EOF.
    """

    for line in _load_intro(data_dir):
        if line and line == line.lstrip():
            line = styler.paint("heading", line)
        write(line + "\n")

    prompts = load_prompts(data_dir / "prompts.txt")
    if "intro" not in prompts:
        raise ValueError("missing prompt id: intro")

    label = styler.paint("prompt", prompts["intro"])
    return Prompt(write, read).ask(label, echo)
