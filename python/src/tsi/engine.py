"""Game engine: command dispatch, turn pipeline, and Neighbor movement.

The engine is the only mutable session object. It owns the current immutable
``World`` snapshot, the Neighbor DFA state, and the PRNG. It returns structured
``EngineResult`` values rather than text, so rendering stays in a later module.

Phase 4 scope: dispatch, action validation, the three canonical ``use``
effects, the turn pipeline, surface events, deterministic room movement, and
terminal gating. Encounters, crafting, recruitment, and the ending policy are
deliberately out of scope. See ``docs/spec/turn-order.md``.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

from tsi.commands import (
    Command,
    EmptyLine,
    Grammar,
    ParseError,
    load_default as load_grammar,
    parse,
)
from tsi.fsm import Machine, load_default as load_machine
from tsi.rng import Rng
from tsi.world import (
    COMMON_ROOMS,
    ROOM_EXITS,
    Item,
    LadderState,
    Room,
    Surface,
    SurfaceState,
    World,
    initial_world,
)

ResultKind = Literal["empty", "rejected", "info", "quit", "turn", "terminal"]
DrawKind = Literal["d6", "room"]

TERMINAL_MESSAGE = "error: the game is over"


@dataclass(frozen=True)
class Draw:
    """One logical RNG draw, in the order the engine consumed it."""

    kind: DrawKind
    value: int


@dataclass(frozen=True)
class EngineResult:
    """The outcome of one ``Engine.submit`` call.

    ``terminal`` mirrors the Neighbor DFA, not the game's victory/defeat
    verdict. ``World.outcome`` stays ``PLAYING`` throughout Phase 4.
    """

    kind: ResultKind
    world: World
    dfa_state: str
    terminal: bool
    message: str | None = None
    info: str | None = None
    emitted: tuple[str, ...] = ()
    draws: tuple[Draw, ...] = ()


@dataclass(frozen=True)
class _Action:
    """A validated action: the next world snapshot and the player symbol."""

    world: World
    symbol: str | None


def probe_surface(dfa_state: str, world: World) -> Surface | None:
    """Return the surface a probe state is testing, or ``None``.

    ``BREAKING_IN`` uses ``world.forced_surface``; a missing record is an engine
    invariant violation, not a recoverable game state.
    """

    if dfa_state == "PROBING_DOOR":
        return Surface.DOOR
    if dfa_state == "PROBING_WINDOW":
        return Surface.WINDOW
    if dfa_state == "BREAKING_IN":
        if world.forced_surface is None:
            raise ValueError("BREAKING_IN requires forced_surface")
        return world.forced_surface
    return None


def surface_state(world: World, surface: Surface) -> SurfaceState:
    """Return the current condition of *surface*."""

    return world.door if surface is Surface.DOOR else world.window


def surface_event(state: SurfaceState) -> str:
    """Map a surface condition to its DFA symbol."""

    if state is SurfaceState.OPEN:
        return "SURFACE_OPEN"
    if state is SurfaceState.SECURED:
        return "SURFACE_SECURED"
    return "SURFACE_BARRICADED"


def neighbor_room_candidates(current: Room | None) -> tuple[Room, ...]:
    """Return the common rooms the Neighbor may move to from *current*.

    ``None`` (outside) and an inconsistent ``APARTMENT`` both yield every
    common room. Otherwise only adjacent common rooms are returned, always in
    canonical ``COMMON_ROOMS`` order.
    """

    if current is None or current is Room.APARTMENT:
        return COMMON_ROOMS
    return tuple(
        room for room in COMMON_ROOMS if room in ROOM_EXITS[current]
    )


def neighbor_observable(dfa_state: str, world: World) -> str:
    """Return the spec's player-visible Neighbor label for *dfa_state*."""

    if dfa_state in ("ASLEEP", "STIRRING"):
        return "distant"
    if dfa_state == "PROWLING":
        return "roaming"
    if dfa_state == "PROBING_DOOR":
        return "at the door"
    if dfa_state == "PROBING_WINDOW":
        return "at the window"
    if dfa_state == "BREAKING_IN":
        surface = probe_surface(dfa_state, world)
        return "at the door" if surface is Surface.DOOR else "at the window"
    if dfa_state == "RETREAT":
        return "retreating"
    if dfa_state == "GONE":
        return "gone"
    if dfa_state == "INSIDE":
        return "inside"
    if dfa_state == "DECIDING":
        raise ValueError("DECIDING is transient and has no observable state")
    raise ValueError(f"unknown DFA state {dfa_state!r}")


def _require_arg(command: Command, slot: str) -> str:
    value = command.arg(slot)
    if value is None:
        raise AssertionError(
            f"parser omitted {slot!r} for {command.name!r}"
        )
    return value


class Engine:
    """Mutable session state around the immutable world and frozen DFA."""

    def __init__(
        self,
        machine: Machine,
        grammar: Grammar,
        seed: int = 42,
        world: World | None = None,
        dfa_state: str | None = None,
    ) -> None:
        if dfa_state is not None and dfa_state not in machine.states:
            raise ValueError(f"unknown DFA state {dfa_state!r}")
        self._machine = machine
        self._grammar = grammar
        self._rng = Rng(seed)
        self._seed = seed
        self._world = world if world is not None else initial_world()
        self._dfa_state = dfa_state if dfa_state is not None else machine.start
        self._draw_count = 0

    @classmethod
    def from_default(
        cls, data_dir: Path | None = None, seed: int = 42
    ) -> "Engine":
        """Load the shipped grammar and DFA and start a fresh session."""

        return cls(
            load_machine(data_dir),
            load_grammar(data_dir),
            seed=seed,
        )

    @property
    def world(self) -> World:
        return self._world

    @property
    def dfa_state(self) -> str:
        return self._dfa_state

    @property
    def seed(self) -> int:
        return self._seed

    @property
    def terminal(self) -> bool:
        return self._machine.is_terminal(self._dfa_state)

    @property
    def draw_count(self) -> int:
        """Number of logical RNG draws consumed since construction."""

        return self._draw_count

    def submit(self, line: str) -> EngineResult:
        """Parse and apply one input line.

        Empty lines, syntax errors, informational commands, and ``quit`` never
        consume a turn. Gameplay commands are gated once the DFA is terminal.
        """

        parsed = parse(line, self._grammar)
        if isinstance(parsed, EmptyLine):
            return self._result("empty")
        if isinstance(parsed, ParseError):
            return self._result("rejected", message=parsed.message)
        if parsed.kind == "quit":
            return self._result("quit")
        if parsed.kind == "info":
            return self._result("info", info=parsed.name)
        if self.terminal:
            return self._result("terminal", message=TERMINAL_MESSAGE)
        return self._apply(parsed)

    def _result(
        self,
        kind: ResultKind,
        *,
        message: str | None = None,
        info: str | None = None,
        emitted: tuple[str, ...] = (),
        draws: tuple[Draw, ...] = (),
    ) -> EngineResult:
        return EngineResult(
            kind=kind,
            world=self._world,
            dfa_state=self._dfa_state,
            terminal=self.terminal,
            message=message,
            info=info,
            emitted=emitted,
            draws=draws,
        )

    def _apply(self, command: Command) -> EngineResult:
        resolved = self._resolve(command)
        if isinstance(resolved, str):
            return self._result("rejected", message=resolved)

        world = resolved.world
        state = self._dfa_state
        emitted: list[str] = []
        draws: list[Draw] = []

        if resolved.symbol is not None:
            state, world = self._feed(
                state, world, resolved.symbol, None, emitted
            )

        surface = probe_surface(state, world)
        if surface is None:
            state, world = self._feed(
                state, world, "TURN_END", None, emitted
            )
        else:
            event = surface_event(surface_state(world, surface))
            state, world = self._feed(state, world, event, surface, emitted)

        while state == "DECIDING":
            die = self._rng.d6()
            self._draw_count += 1
            draws.append(Draw("d6", die))
            state, world = self._feed(
                state, world, f"ROLL_{die}", None, emitted
            )

        if state == "PROWLING":
            candidates = neighbor_room_candidates(world.neighbor_room)
            index = self._rng.below(len(candidates))
            self._draw_count += 1
            draws.append(Draw("room", index))
            world = replace(world, neighbor_room=candidates[index])
        elif state == "INSIDE":
            world = replace(world, neighbor_room=Room.APARTMENT)
        else:
            world = replace(world, neighbor_room=None)

        self._world = world
        self._dfa_state = state
        return self._result("turn", emitted=tuple(emitted), draws=tuple(draws))

    def _feed(
        self,
        state: str,
        world: World,
        symbol: str,
        surface: Surface | None,
        emitted: list[str],
    ) -> tuple[str, World]:
        """Feed one symbol and maintain ``forced_surface`` on entry/exit."""

        before = state
        after = self._machine.step(before, symbol)
        emitted.append(symbol)

        if after == "BREAKING_IN" and before != "BREAKING_IN":
            if surface is None:
                raise RuntimeError(
                    "entered BREAKING_IN without a tested surface"
                )
            world = replace(world, forced_surface=surface)
        elif before == "BREAKING_IN" and after != "BREAKING_IN":
            world = replace(world, forced_surface=None)

        return after, world

    def _resolve(self, command: Command) -> _Action | str:
        if command.name == "wait":
            return _Action(
                replace(self._world, turn=self._world.turn + 1), None
            )
        if command.name == "go":
            return self._do_go(command)
        if command.name == "take":
            return self._do_take(command)
        if command.name == "use":
            return self._do_use(command)
        if command.name == "talk":
            return self._do_talk()
        raise AssertionError(f"unhandled command {command.name!r}")

    def _do_go(self, command: Command) -> _Action | str:
        room = Room(_require_arg(command, "room"))
        world = self._world
        if room is world.player_room or room not in ROOM_EXITS[world.player_room]:
            return "error: there is no exit that way"
        if world.door is SurfaceState.BARRICADED and (
            world.player_room is Room.APARTMENT or room is Room.APARTMENT
        ):
            return "error: the door is blocked"
        return _Action(
            replace(world, player_room=room, turn=world.turn + 1),
            "PLAYER_NOISE",
        )

    def _do_take(self, command: Command) -> _Action | str:
        item = Item(_require_arg(command, "item"))
        world = self._world
        if item not in world.room_items[world.player_room]:
            return f"error: there is no {item.value} here"

        room_items = dict(world.room_items)
        room_items[world.player_room] = (
            world.room_items[world.player_room] - {item}
        )
        resources = world.barricade_resources + (
            1 if item is Item.PANELS else 0
        )
        return _Action(
            replace(
                world,
                room_items=room_items,
                inventory=world.inventory | {item},
                barricade_resources=resources,
                turn=world.turn + 1,
            ),
            "PLAYER_NOISE",
        )

    def _do_use(self, command: Command) -> _Action | str:
        item = Item(_require_arg(command, "item"))
        target = _require_arg(command, "target")
        if item is Item.COUCH and target == "door":
            return self._use_couch()
        if item is Item.PANELS and target == "window":
            return self._use_panels()
        if item is Item.SCREWDRIVER and target == "ladder":
            return self._use_screwdriver()
        return "error: that does not work"

    def _use_couch(self) -> _Action | str:
        world = self._world
        if world.player_room is not Room.APARTMENT:
            return "error: you must be in the apartment"
        if world.door is SurfaceState.BARRICADED:
            return "error: the door is already barricaded"
        carried = Item.COUCH in world.inventory
        in_room = Item.COUCH in world.room_items[Room.APARTMENT]
        if not carried and not in_room:
            return "error: there is no couch here"
        if world.barricade_resources < 1:
            return "error: you have no barricade materials"

        if carried:
            inventory = world.inventory - {Item.COUCH}
            room_items = dict(world.room_items)
        else:
            inventory = world.inventory
            room_items = dict(world.room_items)
            room_items[Room.APARTMENT] = (
                room_items[Room.APARTMENT] - {Item.COUCH}
            )
        return _Action(
            replace(
                world,
                door=SurfaceState.BARRICADED,
                inventory=inventory,
                room_items=room_items,
                barricade_resources=world.barricade_resources - 1,
                turn=world.turn + 1,
            ),
            "PLAYER_BARRICADE",
        )

    def _use_panels(self) -> _Action | str:
        world = self._world
        if world.player_room is not Room.APARTMENT:
            return "error: you must be in the apartment"
        if world.window is SurfaceState.BARRICADED:
            return "error: the window is already barricaded"
        if Item.PANELS not in world.inventory:
            return "error: you do not have the panels"
        if world.barricade_resources < 1:
            return "error: you have no barricade materials"
        return _Action(
            replace(
                world,
                window=SurfaceState.BARRICADED,
                inventory=world.inventory - {Item.PANELS},
                barricade_resources=world.barricade_resources - 1,
                turn=world.turn + 1,
            ),
            "PLAYER_BARRICADE",
        )

    def _use_screwdriver(self) -> _Action | str:
        world = self._world
        if world.player_room is not Room.ROOF:
            return "error: you must be on the roof"
        if world.ladder is LadderState.BROKEN:
            return "error: the ladder is already broken"
        if Item.SCREWDRIVER not in world.inventory:
            return "error: you do not have the screwdriver"
        return _Action(
            replace(world, ladder=LadderState.BROKEN, turn=world.turn + 1),
            "PLAYER_NOISE",
        )

    def _do_talk(self) -> _Action | str:
        world = self._world
        if (
            world.neighbor_room is not None
            and world.neighbor_room is world.player_room
        ):
            return "error: you cannot talk right now"
        return "error: there is no one to talk to"
