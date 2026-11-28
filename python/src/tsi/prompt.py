"""A reusable prompt that leaves the cursor on the input line.

The prompt writes ``<label> > `` with no newline, reads one event, then echoes
that event and a newline. Scripted runs supply events from a file; interactive
runs read raw keypresses so arrow keys do not get echoed as escape sequences.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Callable

Writer = Callable[[str], None]
Reader = Callable[[], str | None]

MOVE_TOKENS = ("up", "down", "\x1b[A", "\x1b[B")
ENTER_TOKENS = ("", "enter")


class Prompt:
    """Write a labelled prompt, read one event, echo it on the same line."""

    def __init__(self, write: Writer, read: Reader) -> None:
        self.write = write
        self.read = read

    def ask(self, label: str) -> str | None:
        self.write(label + " > ")
        token = self.read()
        if token is None or token in MOVE_TOKENS or token in ENTER_TOKENS:
            # Arrows and Enter have no visible characters; they just finish the
            # input line. EOF is followed by the program's final line.
            self.write("\n")
        else:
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


def make_key_reader() -> Reader:
    """Read decoded keypresses from an interactive terminal."""
    if not sys.stdin.isatty():
        # Piped stdin has no terminal to put in raw mode; fall back to lines.
        def read_line() -> str | None:
            line = sys.stdin.readline()
            if line == "":
                return None
            return line.rstrip("\n").rstrip("\r")

        return read_line
    if os.name == "nt":
        return _windows_key_reader()
    return _posix_key_reader()


def _posix_key_reader() -> Reader:
    import select
    import termios
    import tty

    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)

    def read_key() -> str | None:
        tty.setraw(fd)
        try:
            first = os.read(fd, 1)
            if not first or first in (b"\x03", b"\x04"):
                return None
            if first == b"\x1b":
                # ESC [ A / ESC [ B. The extra bytes normally arrive in the
                # same burst; a short timeout keeps a lone Escape from hanging.
                tail = bytearray()
                for _ in range(2):
                    ready, _, _ = select.select([fd], [], [], 0.1)
                    if not ready:
                        break
                    tail += os.read(fd, 1)
                if tail == b"[A":
                    return "up"
                if tail == b"[B":
                    return "down"
                return "\x1b"
            if first in (b"\r", b"\n"):
                return ""
            return first.decode("ascii", "replace")
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, saved)

    return read_key


def _windows_key_reader() -> Reader:
    import msvcrt

    def read_key() -> str | None:
        first = msvcrt.getwch()
        if first in ("\x03", "\x04"):
            return None
        if first in ("\r", "\n"):
            return ""
        if first in ("\x00", "\xe0"):
            second = msvcrt.getwch()
            if second == "H":
                return "up"
            if second == "P":
                return "down"
            return "\x1b"
        return first

    return read_key
