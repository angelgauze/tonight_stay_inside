"""Tests for the DFA loader and validator.

Most of these assert that bad data is *rejected*. A validator that only ever
sees valid input is indistinguishable from no validator.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tsi.fsm import FsmError, ROLL_EVENTS, load_default, load_machine


def write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_shipped_machine_is_valid() -> None:
    machine = load_default()
    assert machine.start == "ASLEEP"
    assert machine.terminal == {"GONE"}
    assert len(machine.states) == 6
    assert len(machine.events) == 8
    assert len(machine.delta) == 48
    assert len(machine.delta) == len(machine.states) * len(machine.events)


def test_shipped_machine_has_no_break_in_states() -> None:
    machine = load_default()
    for removed in ("PROBING_DOOR", "PROBING_WINDOW", "BREAKING_IN", "INSIDE"):
        assert removed not in machine.states
    for removed in (
        "PLAYER_HIDE",
        "PLAYER_BARRICADE",
        "PLAYER_LOCK",
        "SURFACE_OPEN",
        "SURFACE_SECURED",
        "SURFACE_BARRICADED",
    ):
        assert removed not in machine.events


def test_shipped_delta_is_total() -> None:
    machine = load_default()
    for state in machine.states:
        for event in machine.events:
            assert (state, event) in machine.delta


def test_step_follows_the_table() -> None:
    machine = load_default()
    assert machine.step("ASLEEP", "TURN_END") == "STIRRING"
    assert machine.step("STIRRING", "TURN_END") == "PROWLING"
    assert machine.step("PROWLING", "TURN_END") == "DECIDING"
    assert machine.step("PROWLING", "PLAYER_NOISE") == "PROWLING"
    assert machine.step("DECIDING", "ROLL_6") == "RETREAT"
    assert machine.step("RETREAT", "PLAYER_NOISE") == "PROWLING"
    assert machine.step("RETREAT", "TURN_END") == "GONE"


def test_deciding_is_the_only_roll_receiver() -> None:
    machine = load_default()
    assert machine.roll_receiving_states() == ("DECIDING",)
    for event in ROLL_EVENTS:
        assert machine.step("DECIDING", event) != "DECIDING"


def test_terminal_states_are_absorbing() -> None:
    machine = load_default()
    for state in machine.terminal:
        for event in machine.events:
            assert machine.step(state, event) == state


def test_default_expands_and_explicit_overrides(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        "m.fsm",
        """
        S A start
        S B
        E X
        E Y
        T A * A
        T A X B
        T B * B
        """,
    )
    machine = load_machine([path])
    assert machine.step("A", "X") == "B"
    assert machine.step("A", "Y") == "A"
    assert machine.step("B", "X") == "B"


def test_dump_is_sorted_and_stable(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        "m.fsm",
        """
        S B
        S A start
        E Y
        E X
        T A * A
        T A X B
        T B * B
        """,
    )
    first = load_machine([path]).dump()
    second = load_machine([path]).dump()
    assert first == second
    # States keep declaration order; delta rows are grouped by state, then
    # ordered by the declared event order.
    assert first.startswith("state B\nstate A start\n")
    assert "delta A Y A\n" in first
    assert "delta A X B\n" in first


def test_missing_transition_is_rejected(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        "m.fsm",
        """
        S A start
        S B
        E X
        T A X B
        """,
    )
    with pytest.raises(FsmError) as exc:
        load_machine([path])
    assert any("not total" in e for e in exc.value.errors)


def test_unreachable_state_is_rejected(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        "m.fsm",
        """
        S A start
        S B
        E X
        T A * A
        T B * B
        """,
    )
    with pytest.raises(FsmError) as exc:
        load_machine([path])
    assert any("unreachable" in e for e in exc.value.errors)


def test_duplicate_transition_is_rejected(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        "m.fsm",
        """
        S A start
        E X
        T A X A
        T A X A
        """,
    )
    with pytest.raises(FsmError) as exc:
        load_machine([path])
    assert any("duplicate transition" in e for e in exc.value.errors)


def test_undeclared_state_is_rejected(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        "m.fsm",
        """
        S A start
        E X
        T A X GHOST
        """,
    )
    with pytest.raises(FsmError) as exc:
        load_machine([path])
    assert any("undeclared target state" in e for e in exc.value.errors)


def test_terminal_state_must_be_absorbing(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        "m.fsm",
        """
        S A start
        S B terminal
        E X
        T A * B
        T B X A
        """,
    )
    with pytest.raises(FsmError) as exc:
        load_machine([path])
    assert any("not absorbing" in e for e in exc.value.errors)


def test_roll_into_itself_is_rejected(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        "m.fsm",
        """
        S A start
        S D
        E X
        E ROLL_1
        E ROLL_2
        E ROLL_3
        E ROLL_4
        E ROLL_5
        E ROLL_6
        T A * D
        T D * D
        T D ROLL_1 D
        T D ROLL_2 A
        T D ROLL_3 A
        T D ROLL_4 A
        T D ROLL_5 A
        T D ROLL_6 A
        """,
    )
    with pytest.raises(FsmError) as exc:
        load_machine([path])
    assert any("rolls into itself" in e for e in exc.value.errors)


def test_roll_face_must_be_explicit(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        "m.fsm",
        """
        S A start
        S D
        E X
        E ROLL_1
        E ROLL_2
        E ROLL_3
        E ROLL_4
        E ROLL_5
        E ROLL_6
        T A * D
        T D * D
        T D ROLL_1 A
        T D ROLL_2 A
        T D ROLL_3 A
        T D ROLL_4 A
        T D ROLL_5 A
        """,
    )
    with pytest.raises(FsmError) as exc:
        load_machine([path])
    assert any("no explicit ROLL_6" in e for e in exc.value.errors)
