"""Interactive screen presentation helpers.

Clearing is a presentation detail: only interactive TTY runs use it, so
scripted output stays byte-identical for the golden transcripts and the parity
harness. See docs/spec/menu.md.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable

from tsi.prompt import Writer

# Home the cursor, then erase from there to the end of the screen. Unlike
# ``ESC [ 2 J`` this leaves the scrollback above the menu intact.
CLEAR_TO_END = "\x1b[H\x1b[J"


def make_clear(write: Writer) -> Callable[[], None] | None:
    """Return a callback that clears the menu frame, or ``None`` if unsupported.

    Only interactive TTYs qualify. Piped or scripted runs must not receive
    escape bytes, or the golden transcripts and parity diff would change.
    """
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return None
    if not _enable_windows_ansi():
        return None

    def clear() -> None:
        write(CLEAR_TO_END)

    return clear


def _enable_windows_ansi() -> bool:
    """Enable VT escape processing on Windows consoles; True elsewhere."""
    if os.name != "nt":
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        enable_vt = 0x0004  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
        return bool(kernel32.SetConsoleMode(handle, mode.value | enable_vt))
    except (AttributeError, OSError, ValueError):
        return False
