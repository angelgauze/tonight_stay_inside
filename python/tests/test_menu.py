"""Tests for the main menu, its prompt, and its sound trace."""

from __future__ import annotations

from pathlib import Path

from tsi.menu import Menu
from tsi.prompt import Prompt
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
ROWS = ["1 Play", "2 Exit"]


def frame(echo: str = "") -> list[str]:
    return TITLE + ROWS + [PROMPT + echo]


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


def run_screen(script: list[str]) -> tuple[str, list[str], list[str], list[int]]:
    """Run like a TTY would, with a clear callback instead of a real screen."""
    out = Collector()
    sound = Sound.load(SOUND_FILE, False)
    clears: list[int] = []
    menu = Menu.load(MENU_FILE, out, sound, clear=lambda: clears.append(1))
    action = menu.run(lambda: script.pop(0) if script else None)
    assert out.pending == ""
    return action, out.lines, sound.trace, clears


def test_play_by_number() -> None:
    action, out, trace = run(["1"])
    assert action == "play"
    assert out == frame("1") + ["== starting game =="]
    assert trace == ["menu_play 1320 90"]


def test_play_by_label() -> None:
    action, out, trace = run(["play"])
    assert action == "play"
    assert out == frame("play") + ["== starting game =="]
    assert trace == ["menu_play 1320 90"]


def test_label_is_case_insensitive() -> None:
    action, out, trace = run(["PLAY"])
    assert action == "play"
    assert out == frame("PLAY") + ["== starting game =="]
    assert trace == ["menu_play 1320 90"]


def test_exit_by_number() -> None:
    action, out, trace = run(["2"])
    assert action == "exit"
    assert out == frame("2") + ["== goodbye =="]
    assert trace == ["menu_exit 660 120"]


def test_exit_by_label() -> None:
    action, out, trace = run(["exit"])
    assert action == "exit"
    assert out == frame("exit") + ["== goodbye =="]
    assert trace == ["menu_exit 660 120"]


def test_empty_enter_silently_reprompts() -> None:
    action, out, trace = run(["", "2"])
    assert action == "exit"
    assert out == frame() + [PROMPT + "2", "== goodbye =="]
    assert trace == ["menu_exit 660 120"]


def test_invalid_key_reprompts() -> None:
    action, out, trace = run(["x", "1"])
    assert action == "play"
    assert out == frame("x") + ["error: invalid menu choice"] + frame("1") + [
        "== starting game =="
    ]
    assert trace == ["menu_error 220 120", "menu_play 1320 90"]


def test_arrow_tokens_are_invalid() -> None:
    action, out, trace = run(["down", "\x1b[A", "2"])
    assert action == "exit"
    assert out.count("error: invalid menu choice") == 2
    assert trace == [
        "menu_error 220 120",
        "menu_error 220 120",
        "menu_exit 660 120",
    ]


def test_eof_exits() -> None:
    action, out, trace = run([])
    assert action == "exit"
    assert out == frame() + ["== goodbye =="]
    assert trace == ["menu_exit 660 120"]


def test_unknown_number_is_invalid() -> None:
    action, out, trace = run(["9", "1"])
    assert action == "play"
    assert out.count("error: invalid menu choice") == 1
    assert trace == ["menu_error 220 120", "menu_play 1320 90"]


def test_screen_mode_clears_and_paints_the_error_inside_the_frame() -> None:
    action, out, trace, clears = run_screen(["x", "1"])
    assert action == "play"
    assert out == frame("x") + TITLE + ROWS + [
        "error: invalid menu choice",
        PROMPT + "1",
        "== starting game ==",
    ]
    assert clears == [1, 1]
    assert trace == ["menu_error 220 120", "menu_play 1320 90"]


def test_screen_mode_repaints_on_empty_enter() -> None:
    action, out, trace, clears = run_screen(["", "1"])
    assert action == "play"
    assert out == frame() + TITLE + ROWS + [PROMPT + "1", "== starting game =="]
    assert clears == [1, 1]
    assert trace == ["menu_play 1320 90"]


def test_prompt_does_not_double_echo_interactive_input() -> None:
    out = Collector()
    prompt = Prompt(out, lambda: "1")
    assert prompt.ask("choose option", echo=False) == "1"
    assert out.pending == "choose option > "
    assert out.lines == []


def test_prompt_breaks_the_line_on_eof_without_echo() -> None:
    out = Collector()
    prompt = Prompt(out, lambda: None)
    assert prompt.ask("choose option", echo=False) is None
    assert out.lines == ["choose option > "]
