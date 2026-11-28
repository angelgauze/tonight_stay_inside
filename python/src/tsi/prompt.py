"""A reusable prompt that reads one line per event.

The prompt writes ``<label> > `` with no newline, reads one line, and in
stream mode echoes the token so transcripts stay readable. Interactive runs
let the terminal echo the typed line, so the prompt must not echo it twice.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

Writer = Callable[[str], None]
Reader = Callable[[], str | None]


class Prompt:
    """Write a labelled prompt and read one line."""

    def __init__(self, write: Writer, read: Reader) -> None:
        self.write = write
        self.read = read

    def ask(self, label: str, echo: bool = True) -> str | None:
        self.write(label + " > ")
        token = self.read()
        if token is None:
            # EOF leaves the cursor on the prompt line.
            self.write("\n")
        elif echo:
            # Scripted and piped runs have no terminal echo of their own.
            self.write(token + "\n")
        return token


def load_prompts(path: Path) -> dict[str, str]:
    """Load ``<menu-id> <label>`` rows from a shared UTF-8 text file."""
    prompts: dict[str, str] = {}
    for raw in path.read_text(encoding="ascii").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(maxsplit=1)
        if len(parts) != 2:
            raise ValueError(f"bad prompt row: {raw!r}")
        menu_id, label = parts
        if menu_id in prompts:
            raise ValueError(f"duplicate prompt id: {menu_id!r}")
        prompts[menu_id] = label
    if not prompts:
        raise ValueError("prompt table is empty")
    return prompts
