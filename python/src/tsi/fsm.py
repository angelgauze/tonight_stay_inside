"""Loader, validator and stepper for the game's data-driven DFAs.

The same code loads the Neighbor controller (``neighbor.fsm`` plus
``roll.table``) and the separate recruitment dialogue (``dialogue.fsm``). This
is the reference implementation. `java/` and `cpp/` mirror it exactly; the
rules enforced here are the ones listed in docs/spec/fsm.md under "Load-time
validation".

The data is two line-oriented files:

    S <state> [start|terminal]
    E <event>
    T <state> <event|*> <next-state>

`*` declares a state's default transition. Defaults are expanded at load time
so the in-memory delta is total over states x events, which is what makes it a
DFA rather than a partial function.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator

DEFAULT = "*"
ROLL_EVENTS: tuple[str, ...] = tuple(f"ROLL_{i}" for i in range(1, 7))


class FsmError(Exception):
    """The transition data is not a valid DFA. `errors` holds every problem."""

    def __init__(self, errors: Iterable[str]) -> None:
        self.errors: list[str] = list(errors)
        super().__init__("\n".join(self.errors))


@dataclass(frozen=True)
class Machine:
    states: tuple[str, ...]
    start: str
    terminal: frozenset[str]
    events: tuple[str, ...]
    delta: dict[tuple[str, str], str]
    roll_states: frozenset[str]

    def step(self, state: str, event: str) -> str:
        """Feed one symbol to the machine. Delta is total, so this cannot fail."""
        try:
            return self.delta[(state, event)]
        except KeyError:
            raise KeyError(f"no transition from {state!r} on {event!r}") from None

    def is_terminal(self, state: str) -> bool:
        return state in self.terminal

    def roll_receiving_states(self) -> tuple[str, ...]:
        """States that explicitly consume a die roll, in sorted order.

        Derived from the *declared* rows, not from the expanded delta: every
        state has a ROLL_* entry after expansion because of its default, and
        counting those would make every self-looping state look like it rolls.
        """
        return tuple(sorted(self.roll_states))

    def dump(self) -> str:
        """Canonical serialisation. Sorted so all three languages can diff it."""
        lines: list[str] = []
        for state in self.states:
            marker = " start" if state == self.start else ""
            if state in self.terminal:
                marker += " terminal"
            lines.append(f"state {state}{marker}")
        for event in self.events:
            lines.append(f"event {event}")
        for state in self.states:
            for event in self.events:
                lines.append(f"delta {state} {event} {self.delta[(state, event)]}")
        return "\n".join(lines) + "\n"


def _records(path: Path) -> Iterator[tuple[str, int, list[str]]]:
    text = path.read_text(encoding="utf-8")
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        yield str(path), lineno, line.split()


def load_machine(paths: Iterable[Path]) -> Machine:
    """Parse, expand defaults, validate. Raises FsmError listing every problem."""
    state_order: list[str] = []
    declared: set[str] = set()
    start: str | None = None
    terminal: set[str] = set()
    event_order: list[str] = []
    declared_events: set[str] = set()
    explicit: dict[tuple[str, str], str] = {}
    explicit_origin: dict[tuple[str, str], str] = {}
    defaults: dict[str, str] = {}
    errors: list[str] = []

    for path, lineno, fields in (
        record for p in paths for record in _records(p)
    ):
        where = f"{path}:{lineno}"
        kind = fields[0]

        if kind == "S":
            if len(fields) not in (2, 3):
                errors.append(f"{where}: expected 'S <state> [start|terminal]'")
                continue
            name = fields[1]
            if name in declared:
                errors.append(f"{where}: state {name!r} declared twice")
                continue
            declared.add(name)
            state_order.append(name)
            flag = fields[2] if len(fields) == 3 else ""
            if flag == "start":
                if start is not None:
                    errors.append(f"{where}: second start state (already {start!r})")
                start = name
            elif flag == "terminal":
                terminal.add(name)
            elif flag:
                errors.append(f"{where}: unknown state flag {flag!r}")

        elif kind == "E":
            if len(fields) != 2:
                errors.append(f"{where}: expected 'E <event>'")
                continue
            name = fields[1]
            if name in declared_events:
                errors.append(f"{where}: event {name!r} declared twice")
                continue
            declared_events.add(name)
            event_order.append(name)

        elif kind == "T":
            if len(fields) != 4:
                errors.append(f"{where}: expected 'T <state> <event|*> <next>'")
                continue
            _, source, event, target = fields
            if event == DEFAULT:
                if source in defaults:
                    errors.append(f"{where}: duplicate default for {source!r}")
                    continue
                defaults[source] = target
            else:
                key = (source, event)
                if key in explicit:
                    errors.append(
                        f"{where}: duplicate transition {source} --{event}--> "
                        f"(already set at {explicit_origin[key]})"
                    )
                    continue
                explicit[key] = target
                explicit_origin[key] = where

        else:
            errors.append(f"{where}: unknown record type {kind!r}")

    # Rule 1 and 2: everything referenced must be declared.
    for (source, event), target in explicit.items():
        where = explicit_origin[(source, event)]
        if source not in declared:
            errors.append(f"{where}: undeclared state {source!r}")
        if event not in declared_events:
            errors.append(f"{where}: undeclared event {event!r}")
        if target not in declared:
            errors.append(f"{where}: undeclared target state {target!r}")
    for source, target in defaults.items():
        if source not in declared:
            errors.append(f"default for undeclared state {source!r}")
        if target not in declared:
            errors.append(f"default for {source!r} targets undeclared {target!r}")

    # Rule 5: exactly one start state.
    if start is None:
        errors.append("no start state declared")

    if errors:
        raise FsmError(errors)

    assert start is not None  # narrowed by the check above

    # Rule 4: expand defaults, then require totality.
    delta: dict[tuple[str, str], str] = {}
    for state in state_order:
        for event in event_order:
            if (state, event) in explicit:
                delta[(state, event)] = explicit[(state, event)]
            elif state in defaults:
                delta[(state, event)] = defaults[state]
            else:
                errors.append(
                    f"delta is not total: no transition for {state} on {event}"
                )

    # Rule 7: terminal states are absorbing.
    for state in sorted(terminal):
        for event in event_order:
            target = delta.get((state, event))
            if target is not None and target != state:
                errors.append(
                    f"terminal state {state!r} is not absorbing: "
                    f"{event} leads to {target!r}"
                )

    machine = Machine(
        states=tuple(state_order),
        start=start,
        terminal=frozenset(terminal),
        events=tuple(event_order),
        delta=delta,
        roll_states=frozenset(
            source for (source, event) in explicit if event in ROLL_EVENTS
        ),
    )

    # Rule 8: every roll-receiving state must handle all six faces explicitly
    # and must not roll again, so at most one draw happens per turn.
    #
    # Explicit is required: a default would map the roll back to the same
    # state, which is precisely the double-draw this rule forbids.
    for state in machine.roll_receiving_states():
        for event in ROLL_EVENTS:
            target = explicit.get((state, event))
            if target is None:
                errors.append(
                    f"{state} consumes a die but has no explicit {event}; "
                    "a default transition would roll it into itself"
                )
            elif target == state:
                errors.append(
                    f"{state} rolls into itself on {event}; "
                    "that breaks the one-draw-per-turn invariant"
                )

    # Rule 6: no unreachable states.
    if not errors:
        seen = {start}
        frontier = [start]
        while frontier:
            state = frontier.pop()
            for event in event_order:
                nxt = delta[(state, event)]
                if nxt not in seen:
                    seen.add(nxt)
                    frontier.append(nxt)
        for state in state_order:
            if state not in seen:
                errors.append(f"state {state!r} is unreachable from {start!r}")

    if errors:
        raise FsmError(errors)
    return machine


def load_default(data_dir: Path | None = None) -> Machine:
    """Load the shipped Neighbor controller from data/."""
    root = data_dir or Path(__file__).resolve().parents[3] / "data"
    return load_machine([root / "neighbor.fsm", root / "roll.table"])


def load_dialogue(data_dir: Path | None = None) -> Machine:
    """Load the shipped recruitment dialogue DFA from data/."""
    root = data_dir or Path(__file__).resolve().parents[3] / "data"
    return load_machine([root / "dialogue.fsm"])
