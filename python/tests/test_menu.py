"""Tests for the main menu, its prompt, and its sound trace."""

from __future__ import annotations

from pathlib import Path

from tsi.menu import Menu
from tsi.sound import Sound

ROOT = Path(__file__).resolve().parents[2]
MENU_FILE = ROOT / "data" / "menu.txt"
SOUND_FILE = ROOT / "data" / "sounds.txt"


def load_title() -> list[str]:
    text = (ROOT / "data" / "menu_title.txt").read_text(encoding="utf-8")
    lines = [line.rstrip() for line in text.replace("\u00a0", " ").splitlines()]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return lines


TITLE = load_title()
PROMPT = "choose option > "
ROWS_PLAY = [">> 1 Play", "   2 Exit"]
ROWS_EXIT = ["   1 Play", ">> 2 Exit"]


def frame(rows: list[str], echo: str = "") -> list[str]:
    return TITLE + rows + [PROMPT + echo]


class Collector:
    """A Writer that turns fragments into complete output lines."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.pending = ""

    def __call__(self, text: str) -> None:
        self.pending += text
        while "\n" in self.pending:
            line, self.pending = self.pending.split("\n", 1)
            self.lines.append(line)


def run(script: list[str]) -> tuple[str, list[str], list[str]]:
    out = Collector()
    sound = Sound.load(SOUND_FILE, False)
    menu = Menu.load(MENU_FILE, out, sound)
    action = menu.run(lambda: script.pop(0) if script else None)
    assert out.pending == ""
    return action, out.lines, sound.trace


def test_play_by_number() -> None:
    action, out, trace = run(["1"])
    assert action == "play"
    assert out == frame(ROWS_PLAY, "1") + ["== starting game =="]
    assert trace == ["menu_play 1320 90"]


def test_exit_by_number() -> None:
    action, out, trace = run(["2"])
    assert action == "exit"
    assert out == frame(ROWS_PLAY, "2") + ["== goodbye =="]
    assert trace == ["menu_exit 660 120"]


def test_empty_enter_silently_reprompts() -> None:
    action, out, trace = run(["down", ""])
    assert action == "exit"
    assert out == frame(ROWS_PLAY) + frame(ROWS_EXIT) + [
        PROMPT,
        "== goodbye ==",
    ]
    assert trace == ["menu_move 880 40", "menu_exit 660 120"]


def test_up_wraps_to_last_row() -> None:
    action, _out, trace = run(["\x1b[A", "enter"])
    assert action == "exit"
    assert trace == ["menu_move 880 40", "menu_exit 660 120"]


def test_invalid_key_reprompts() -> None:
    action, out, trace = run(["x", "1"])
    assert action == "play"
    assert out == frame(ROWS_PLAY, "x") + ["error: invalid menu key"] + frame(
        ROWS_PLAY, "1"
    ) + ["== starting game =="]
    assert trace == ["menu_error 220 120", "menu_play 1320 90"]


def test_eof_exits() -> None:
    action, out, trace = run([])
    assert action == "exit"
    assert out == frame(ROWS_PLAY) + ["== goodbye =="]
    assert trace == ["menu_exit 660 120"]


def test_unknown_number_is_invalid() -> None:
    action, out, trace = run(["9", "1"])
    assert action == "play"
    assert out.count("error: invalid menu key") == 1
    assert trace == ["menu_error 220 120", "menu_play 1320 90"]
