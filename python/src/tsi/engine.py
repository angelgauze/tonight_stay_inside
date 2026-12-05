"""Game engine: command dispatch, turn pipeline, encounters, and endings.

The engine is the only mutable session object. It owns the current immutable
``World`` snapshot, the Neighbor DFA state, the dialogue DFA, and the PRNG. It
returns structured ``EngineResult`` values rather than text, so rendering stays
in a later module.

Scope: exploration actions, occupied-room encounters, d20 checks with equipment
bonuses, the 90-minute countdown, the ending policy, and the five-talk
recruitment dialogue. See ``docs/spec/turn-order.md`` and
``docs/spec/commands.md``.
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
from tsi.fsm import (
    Machine,
    load_default as load_machine,
    load_dialogue,
)
from tsi.rng import Rng
from tsi.world import (
    COMMON_ROOMS,
    DISPOSITION_TALKS,
    ENCOUNTER_MINUTES,
    ENGAGE_TARGET,
    EXPLORATION_MINUTES,
    ITEM_BONUS,
    ROOM_EXITS,
    SPEAR_RECIPE,
    VICTORY_RATING,
    Disposition,
    Encounter,
    EncounterPhase,
    Item,
    LadderState,
    Outcome,
    Room,
    SurfaceState,
    World,
    initial_world,
)

ResultKind = Literal["empty", "rejected", "info", "quit", "turn", "terminal"]
DrawKind = Literal["d6", "room", "d20", "flee", "loss"]

TERMINAL_MESSAGE = "error: the game is over"


@dataclass(frozen=True)
class Draw:
    """One logical RNG draw, in the order the engine consumed it."""

    kind: DrawKind
    value: int


@dataclass(frozen=True)
class Effect:
    """A structured description of what a turn did.

    The engine stays text-free: the renderer maps these values to prose.
    ``detail`` carries the room or item involved, when there is one.
    """

    kind: str
    detail: str | None = None


@dataclass(frozen=True)
class EngineResult:
    """The outcome of one ``Engine.submit`` call.

    ``terminal`` mirrors the Neighbor DFA, not the game's victory/defeat
    verdict. ``World.outcome`` carries the verdict once the countdown expires.
    """

    kind: ResultKind
    world: World
    dfa_state: str
    terminal: bool
    message: str | None = None
    info: str | None = None
    emitted: tuple[str, ...] = ()
    draws: tuple[Draw, ...] = ()
    effect: Effect | None = None


@dataclass(frozen=True)
class _Action:
    """A validated action: the next world snapshot and its DFA effects.

    ``suppress_dfa`` marks encounter and encounter-trigger turns. Those turns
    cost time but do not feed the Neighbor automaton and draw no d6 or room.
    """

    world: World
    symbol: str | None
    suppress_dfa: bool = False
    draws: tuple[Draw, ...] = ()
    effect: Effect | None = None


def _spend(minutes: int, cost: int) -> int:
    """Subtract *cost*, clamping the countdown at zero."""

    return max(0, minutes - cost)


def neighbor_room_candidates(
    current: Room | None, player_room: Room
) -> tuple[Room, ...]:
    """Return the common rooms the Neighbor may move to from *current*.

    ``None`` (outside) and an inconsistent ``APARTMENT`` both yield every
    common room. Otherwise only adjacent common rooms are returned, always in
    canonical ``COMMON_ROOMS`` order. The player's room is always excluded so
    encounters stay player-initiated.
    """

    if current is None or current is Room.APARTMENT:
        pool = COMMON_ROOMS
    else:
        pool = tuple(
            room for room in COMMON_ROOMS if room in ROOM_EXITS[current]
        )
    return tuple(room for room in pool if room is not player_room)


def neighbor_observable(dfa_state: str, world: World) -> str:
    """Return the spec's player-visible Neighbor label for *dfa_state*."""

    if world.recruitment.recruited:
        return "recruited"
    if dfa_state in ("ASLEEP", "STIRRING"):
        return "distant"
    if dfa_state == "PROWLING":
        return "roaming"
    if dfa_state == "RETREAT":
        return "retreating"
    if dfa_state == "GONE":
        return "gone"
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
        *,
        dialogue: Machine | None = None,
    ) -> None:
        if dfa_state is not None and dfa_state not in machine.states:
            raise ValueError(f"unknown DFA state {dfa_state!r}")
        self._machine = machine
        self._grammar = grammar
        self._dialogue = (
            dialogue if dialogue is not None else load_dialogue()
        )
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
            dialogue=load_dialogue(data_dir),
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
        """True when the Neighbor DFA is in a terminal state (``GONE``)."""

        return self._machine.is_terminal(self._dfa_state)

    @property
    def game_over(self) -> bool:
        """True once the ending policy has set a victory or defeat."""

        return self._world.outcome is not Outcome.PLAYING

    @property
    def draw_count(self) -> int:
        """Number of logical RNG draws consumed since construction."""

        return self._draw_count

    def submit(self, line: str) -> EngineResult:
        """Parse and apply one input line.

        Empty lines, syntax errors, informational commands, and ``quit`` never
        consume time. Gameplay commands are gated once the countdown expires.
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
        if self.game_over:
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
        effect: Effect | None = None,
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
            effect=effect,
        )

    def _apply(self, command: Command) -> EngineResult:
        resolved = self._resolve(command)
        if isinstance(resolved, str):
            return self._result("rejected", message=resolved)

        world = resolved.world
        emitted: list[str] = []
        draws: list[Draw] = list(resolved.draws)
        state = self._dfa_state

        if not resolved.suppress_dfa:
            if resolved.symbol is not None:
                state = self._feed(state, resolved.symbol, emitted)
            state = self._feed(state, "TURN_END", emitted)

            while state == "DECIDING":
                die = self._rng.d6()
                self._draw_count += 1
                draws.append(Draw("d6", die))
                state = self._feed(state, f"ROLL_{die}", emitted)

            if world.recruitment.recruited:
                world = replace(world, neighbor_room=Room.APARTMENT)
            elif state == "PROWLING":
                candidates = neighbor_room_candidates(
                    world.neighbor_room, world.player_room
                )
                index = self._rng.below(len(candidates))
                self._draw_count += 1
                draws.append(Draw("room", index))
                world = replace(world, neighbor_room=candidates[index])
            else:
                world = replace(world, neighbor_room=None)

        world = self._settle(world)
        self._world = world
        self._dfa_state = state
        return self._result(
            "turn",
            emitted=tuple(emitted),
            draws=tuple(draws),
            effect=resolved.effect,
        )

    def _feed(self, state: str, symbol: str, emitted: list[str]) -> str:
        """Feed one symbol to the DFA and record it."""

        emitted.append(symbol)
        return self._machine.step(state, symbol)

    def _settle(self, world: World) -> World:
        """Apply the ending policy when the countdown reaches zero."""

        if world.outcome is not Outcome.PLAYING:
            return world
        if world.minutes_remaining > 0:
            return world
        outcome = (
            Outcome.VICTORY
            if world.security_rating >= VICTORY_RATING
            else Outcome.DEFEAT
        )
        return replace(world, outcome=outcome)

    def _resolve(self, command: Command) -> _Action | str:
        if self._world.encounter is not None:
            return self._resolve_encounter(command)

        if command.name == "wait":
            return _Action(
                replace(
                    self._world,
                    minutes_remaining=_spend(
                        self._world.minutes_remaining, EXPLORATION_MINUTES
                    ),
                ),
                None,
                effect=Effect("waited"),
            )
        if command.name == "go":
            return self._do_go(command)
        if command.name == "take":
            return self._do_take(command)
        if command.name == "use":
            return self._do_use(command)
        if command.name == "craft":
            return self._do_craft(command)
        if command.name == "talk":
            return self._do_talk(command)
        if command.name == "engage":
            return "error: there is no one to engage"
        if command.name == "flee":
            return "error: there is nothing to flee from"
        raise AssertionError(f"unhandled command {command.name!r}")

    def _resolve_encounter(self, command: Command) -> _Action | str:
        encounter = self._world.encounter
        assert encounter is not None
        if command.name == "engage":
            if encounter.phase is EncounterPhase.SUBDUED:
                return "error: the neighbor is already subdued"
            return self._do_engage()
        if command.name == "flee":
            return self._do_flee(command)
        if command.name == "talk":
            if encounter.phase is not EncounterPhase.SUBDUED:
                return "error: subdue the neighbor first"
            return self._do_talk(command)
        return "error: deal with the neighbor first"

    def _do_go(self, command: Command) -> _Action | str:
        room = Room(_require_arg(command, "room"))
        world = self._world
        if room is world.player_room or room not in ROOM_EXITS[world.player_room]:
            return "error: there is no exit that way"
        if world.door is SurfaceState.BARRICADED and (
            world.player_room is Room.APARTMENT or room is Room.APARTMENT
        ):
            return "error: the door is blocked"

        minutes = _spend(world.minutes_remaining, EXPLORATION_MINUTES)
        if (
            self._dfa_state == "PROWLING"
            and world.neighbor_room is room
            and not world.recruitment.recruited
        ):
            phase = (
                EncounterPhase.SUBDUED
                if world.recruitment.engagement_won
                else EncounterPhase.HOSTILE
            )
            encounter = Encounter(
                room=room, origin=world.player_room, phase=phase
            )
            return _Action(
                replace(
                    world,
                    player_room=room,
                    encounter=encounter,
                    minutes_remaining=minutes,
                ),
                None,
                suppress_dfa=True,
                effect=Effect("encounter_started", room.value),
            )
        return _Action(
            replace(world, player_room=room, minutes_remaining=minutes),
            "PLAYER_NOISE",
            effect=Effect("moved", room.value),
        )

    def _do_take(self, command: Command) -> _Action | str:
        item = Item(_require_arg(command, "item"))
        world = self._world
        if item in world.room_items[world.player_room]:
            return self._take_from_room(item)

        surface = self._installed_surface(item)
        if surface is not None and world.player_room is Room.APARTMENT:
            return self._take_back(item, surface)
        return f"error: there is no {item.value} here"

    def _take_from_room(self, item: Item) -> _Action:
        world = self._world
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
                minutes_remaining=_spend(
                    world.minutes_remaining, EXPLORATION_MINUTES
                ),
            ),
            "PLAYER_NOISE",
            effect=Effect("took", item.value),
        )

    def _installed_surface(self, item: Item) -> str | None:
        """Return the surface an installed item sits on, if any.

        Only the couch (door) and the window barricade (panels) are
        recoverable. The screwdriver is a tool and is never consumed.
        """

        world = self._world
        if item is Item.COUCH and world.door is SurfaceState.BARRICADED:
            return "door"
        if item is Item.PANELS and world.window is SurfaceState.BARRICADED:
            return "window"
        return None

    def _take_back(self, item: Item, surface: str) -> _Action:
        """Remove an installed couch or window barricade and carry it again."""

        world = self._world
        if surface == "door":
            world = replace(world, door=SurfaceState.OPEN)
        else:
            world = replace(world, window=SurfaceState.SECURED)
        return _Action(
            replace(
                world,
                inventory=world.inventory | {item},
                barricade_resources=world.barricade_resources + 1,
                minutes_remaining=_spend(
                    world.minutes_remaining, EXPLORATION_MINUTES
                ),
            ),
            "PLAYER_NOISE",
            effect=Effect("took_back", item.value),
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
                minutes_remaining=_spend(
                    world.minutes_remaining, EXPLORATION_MINUTES
                ),
            ),
            "PLAYER_NOISE",
            effect=Effect("used_couch"),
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
                minutes_remaining=_spend(
                    world.minutes_remaining, EXPLORATION_MINUTES
                ),
            ),
            "PLAYER_NOISE",
            effect=Effect("used_panels"),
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
            replace(
                world,
                ladder=LadderState.BROKEN,
                minutes_remaining=_spend(
                    world.minutes_remaining, EXPLORATION_MINUTES
                ),
            ),
            "PLAYER_NOISE",
            effect=Effect("used_screwdriver"),
        )

    def _do_craft(self, command: Command) -> _Action | str:
        item = Item(_require_arg(command, "craftable"))
        world = self._world
        if item is not Item.SPEAR:
            return "error: that does not work"
        if Item.SPEAR in world.inventory:
            return "error: you already have a spear"
        if not SPEAR_RECIPE.issubset(world.inventory):
            return "error: you need a mop, knife, and duct tape"
        return _Action(
            replace(
                world,
                inventory=(world.inventory - SPEAR_RECIPE) | {Item.SPEAR},
                minutes_remaining=_spend(
                    world.minutes_remaining, EXPLORATION_MINUTES
                ),
            ),
            "PLAYER_NOISE",
            effect=Effect("crafted_spear"),
        )

    def _do_talk(self, command: Command) -> _Action | str:
        world = self._world
        if world.recruitment.recruited:
            return "error: the neighbor is already on your side"

        encounter = world.encounter
        if encounter is None or encounter.phase is not EncounterPhase.SUBDUED:
            if (
                world.neighbor_room is not None
                and world.neighbor_room is world.player_room
            ):
                return "error: subdue the neighbor first"
            return "error: there is no one to talk to"

        approach = _require_arg(command, "approach").upper()
        current = world.recruitment.disposition
        next_disposition = Disposition(
            self._dialogue.step(current.value, approach)
        )
        recruitment = replace(
            world.recruitment, disposition=next_disposition
        )
        minutes = _spend(world.minutes_remaining, ENCOUNTER_MINUTES)

        if next_disposition is Disposition.RECRUITED:
            return _Action(
                replace(
                    world,
                    recruitment=recruitment,
                    encounter=None,
                    neighbor_room=Room.APARTMENT,
                    minutes_remaining=minutes,
                ),
                None,
                suppress_dfa=True,
                effect=Effect("recruited"),
            )

        if (
            DISPOSITION_TALKS[next_disposition]
            > DISPOSITION_TALKS[current]
        ):
            kind = "talk_advanced"
        elif (
            DISPOSITION_TALKS[next_disposition]
            < DISPOSITION_TALKS[current]
        ):
            kind = "talk_regressed"
        else:
            kind = "talk_stalled"
        return _Action(
            replace(
                world,
                recruitment=recruitment,
                minutes_remaining=minutes,
            ),
            None,
            suppress_dfa=True,
            effect=Effect(kind, next_disposition.value),
        )

    def _do_engage(self) -> _Action | str:
        world = self._world
        encounter = world.encounter
        assert encounter is not None

        roll = self._rng.d20()
        self._draw_count += 1
        draws = [Draw("d20", roll)]
        total = roll + self._item_bonus(world)

        if total >= ENGAGE_TARGET:
            return _Action(
                replace(
                    world,
                    encounter=replace(
                        encounter, phase=EncounterPhase.SUBDUED
                    ),
                    recruitment=replace(
                        world.recruitment, engagement_won=True
                    ),
                    minutes_remaining=_spend(
                        world.minutes_remaining, ENCOUNTER_MINUTES
                    ),
                ),
                None,
                suppress_dfa=True,
                draws=tuple(draws),
                effect=Effect("engage_won"),
            )

        loss = self._rng.below(3) + 8
        self._draw_count += 1
        draws.append(Draw("loss", loss))
        return _Action(
            replace(
                world,
                encounter=None,
                player_room=encounter.origin,
                neighbor_room=encounter.room,
                minutes_remaining=_spend(world.minutes_remaining, loss),
            ),
            None,
            suppress_dfa=True,
            draws=tuple(draws),
            effect=Effect("engage_lost", encounter.origin.value),
        )

    def _do_flee(self, command: Command) -> _Action | str:
        room = Room(_require_arg(command, "room"))
        world = self._world
        encounter = world.encounter
        assert encounter is not None

        if room is encounter.room or room not in ROOM_EXITS[encounter.room]:
            return "error: there is no exit that way"
        if world.door is SurfaceState.BARRICADED and room is Room.APARTMENT:
            return "error: the door is blocked"

        cost = self._rng.below(2) + 2
        self._draw_count += 1
        return _Action(
            replace(
                world,
                encounter=None,
                player_room=room,
                neighbor_room=encounter.room,
                minutes_remaining=_spend(world.minutes_remaining, cost),
            ),
            None,
            suppress_dfa=True,
            draws=(Draw("flee", cost),),
            effect=Effect("fled", room.value),
        )

    def _item_bonus(self, world: World) -> int:
        """Return the highest applicable item bonus, or zero."""

        return max(
            (
                value
                for item, value in ITEM_BONUS.items()
                if item in world.inventory
            ),
            default=0,
        )
