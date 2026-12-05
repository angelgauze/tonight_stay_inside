"""Tests for the interactive turn loop."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from tsi.commands import load_default as load_grammar
from tsi.engine import Engine
from tsi.fsm import load_default as load_machine
from tsi.game import Game
from tsi.world import (
    Item,
    LadderState,
    SurfaceState,
    initial_world,
)

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
MACHINE = load_machine(DATA)
GRAMMAR = load_grammar(DATA)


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


def make_engine(**changes: object) -> Engine:
    world = replace(initial_world(), **changes) if changes else None
    return Engine(MACHINE, GRAMMAR, seed=42, world=world)


def run(
    script: list[str],
    *,
    engine: Engine | None = None,
    clear: list[int] | None = None,
) -> tuple[str, list[str]]:
    out = Collector()
    pending = list(script)
    clears = clear

    def read() -> str | None:
        return pending.pop(0) if pending else None

    callback = (lambda: clears.append(1)) if clears is not None else None
    game = Game(
        engine if engine is not None else make_engine(),
        read,
        out,
        "command",
        clear=callback,
    )
    action = game.run()
    assert out.pending == ""
    return action, out.lines


def test_run_renders_the_prologue_frame_then_status_and_quit() -> None:
    action, lines = run(["status", "quit"])

    assert action == "quit"
    assert lines[0] == "== TONIGHT, STAY INSIDE =="
    assert "seed 000000000000002a   time 0090" in lines
    assert "command > status" in lines
    assert "you       apartment" in lines
    assert lines[-2:] == ["command > quit", "== goodbye =="]
    assert lines.count("== TONIGHT, STAY INSIDE ==") == 1


def test_an_action_renders_exactly_one_new_frame() -> None:
    action, lines = run(["wait", "quit"])

    assert action == "quit"
    assert lines.count("== TONIGHT, STAY INSIDE ==") == 2
    assert "You wait." in lines
    assert "seed 000000000000002a   time 0087" in lines
    assert lines[-2:] == ["command > quit", "== goodbye =="]


def test_rejected_input_prints_an_error_without_a_frame() -> None:
    action, lines = run(["bogus", "quit"])

    assert action == "quit"
    assert "error: unknown command 'bogus'" in lines
    assert lines.count("== TONIGHT, STAY INSIDE ==") == 1


def test_eof_says_goodbye_on_the_prompt_line() -> None:
    action, lines = run([])

    assert action == "quit"
    assert lines[-2:] == ["command > ", "== goodbye =="]


def test_screen_mode_clears_before_the_prologue_and_each_frame() -> None:
    clears: list[int] = []
    action, _ = run(["wait", "quit"], clear=clears)

    assert action == "quit"
    assert clears == [1, 1]


def test_defeat_is_shown_once_when_the_clock_expires() -> None:
    engine = make_engine(minutes_remaining=3)
    action, lines = run(["wait", "status", "quit"], engine=engine)

    assert action == "quit"
    assert lines.count("== THE ENTITY ARRIVES ==") == 1
    assert "Your apartment was not secure enough." in lines
    assert "security  0/5" in lines


def test_victory_is_shown_once_when_enough_objectives_are_done() -> None:
    engine = make_engine(
        minutes_remaining=3,
        door=SurfaceState.BARRICADED,
        ladder=LadderState.BROKEN,
        inventory=frozenset({Item.SPEAR}),
    )
    action, lines = run(["wait", "quit"], engine=engine)

    assert action == "quit"
    assert lines.count("== SURVIVED ==") == 1
    assert "The police arrive and eliminate the entity." in lines


def test_gameplay_after_the_ending_is_rejected_but_info_still_works() -> None:
    engine = make_engine(minutes_remaining=3)
    action, lines = run(["wait", "wait", "status", "quit"], engine=engine)

    assert action == "quit"
    assert "error: the game is over" in lines
    assert lines.count("== THE ENTITY ARRIVES ==") == 1
    assert "you       apartment" in lines
