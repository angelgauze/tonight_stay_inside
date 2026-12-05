"""Tests for the Phase 5 game engine.

Covers dispatch, the exact turn pipeline, the seed-42 integration sequence,
deterministic room movement, exploration actions, occupied-room encounters,
d20 checks with equipment bonuses, the countdown, and the ending policy.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from tsi.commands import load_default as load_grammar
from tsi.engine import (
    Draw,
    Engine,
    neighbor_observable,
    neighbor_room_candidates,
)
from tsi.fsm import load_default as load_machine, load_dialogue
from tsi.world import (
    COMMON_ROOMS,
    ENCOUNTER_MINUTES,
    EXPLORATION_MINUTES,
    START_MINUTES,
    Disposition,
    Encounter,
    EncounterPhase,
    Item,
    LadderState,
    Objective,
    Outcome,
    Recruitment,
    Room,
    SurfaceState,
    World,
    initial_world,
)


ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
MACHINE = load_machine(DATA)
DIALOGUE = load_dialogue(DATA)
GRAMMAR = load_grammar(DATA)

GAMEPLAY_LINES = [
    "wait",
    "go laundry",
    "take couch",
    "use couch on door",
    "use screwdriver on ladder",
    "talk calm",
    "engage",
    "flee laundry",
]


def make_engine(
    *,
    seed: int = 42,
    world: World | None = None,
    dfa_state: str | None = None,
) -> Engine:
    return Engine(
        MACHINE,
        GRAMMAR,
        seed=seed,
        world=world,
        dfa_state=dfa_state,
        dialogue=DIALOGUE,
    )


def world_with(**changes: object) -> World:
    return replace(initial_world(), **changes)


def world_without(room: Room, item: Item, **changes: object) -> World:
    room_items = dict(initial_world().room_items)
    room_items[room] = room_items[room] - {item}
    return replace(initial_world(), room_items=room_items, **changes)


def encounter_world(
    *items: Item,
    room: Room = Room.LAUNDRY,
    origin: Room = Room.APARTMENT,
    **changes: object,
) -> World:
    base = world_with(**changes)
    if items:
        room_items = dict(base.room_items)
        for item in items:
            for held_room, contents in room_items.items():
                if item in contents:
                    room_items[held_room] = contents - {item}
        base = replace(
            base, room_items=room_items, inventory=frozenset(items)
        )
    return replace(
        base,
        player_room=room,
        neighbor_room=room,
        encounter=Encounter(room=room, origin=origin),
    )


def subdued_world(
    *items: Item,
    disposition: Disposition = Disposition.HOSTILE,
    **changes: object,
) -> World:
    """Return a world in the subdued, talkable phase of an encounter."""

    base = encounter_world(*items, **changes)
    assert base.encounter is not None
    return replace(
        base,
        encounter=replace(
            base.encounter, phase=EncounterPhase.SUBDUED
        ),
        recruitment=Recruitment(
            engagement_won=True, disposition=disposition
        ),
    )


def carrying(*items: Item, **changes: object) -> World:
    """Return a world where *items* have been moved into the inventory."""

    base = world_with(**changes)
    room_items = dict(base.room_items)
    for item in items:
        for room, contents in room_items.items():
            if item in contents:
                room_items[room] = contents - {item}
    return replace(
        base, room_items=room_items, inventory=frozenset(items)
    )


def drive_to_gone(engine: Engine) -> None:
    for _ in range(6):
        result = engine.submit("wait")
        assert result.kind == "turn"
    assert engine.dfa_state == "GONE"


# --- construction and dispatch ---------------------------------------------


def test_default_engine_starts_from_the_initial_state() -> None:
    engine = Engine.from_default(DATA)
    assert engine.world == initial_world()
    assert engine.dfa_state == "ASLEEP"
    assert engine.seed == 42
    assert engine.terminal is False
    assert engine.game_over is False
    assert engine.draw_count == 0


def test_injected_world_and_state_are_accepted() -> None:
    world = world_with(player_room=Room.RECEPTION)
    engine = make_engine(world=world, dfa_state="PROWLING")
    assert engine.world is world
    assert engine.dfa_state == "PROWLING"


def test_unknown_dfa_state_is_rejected() -> None:
    with pytest.raises(ValueError):
        make_engine(dfa_state="NOPE")


def test_empty_line_is_not_a_turn() -> None:
    engine = make_engine()
    before = engine.world
    result = engine.submit("   ")
    assert result.kind == "empty"
    assert result.world is before
    assert result.emitted == ()
    assert result.draws == ()
    assert engine.world.minutes_remaining == START_MINUTES


def test_parse_error_is_rejected_without_a_turn() -> None:
    engine = make_engine()
    before = engine.world
    result = engine.submit("dance")
    assert result.kind == "rejected"
    assert result.message == "error: unknown command 'dance'"
    assert result.world is before
    assert result.draws == ()
    assert engine.world.minutes_remaining == START_MINUTES


@pytest.mark.parametrize("line", ["help", "look", "inventory", "status"])
def test_informational_commands_do_not_change_state(line: str) -> None:
    engine = make_engine()
    before = engine.world
    result = engine.submit(line)
    assert result.kind == "info"
    assert result.info == line
    assert result.world is before
    assert result.emitted == ()
    assert result.draws == ()
    assert engine.world.minutes_remaining == START_MINUTES


def test_quit_is_not_a_turn() -> None:
    engine = make_engine()
    before = engine.world
    result = engine.submit("quit")
    assert result.kind == "quit"
    assert result.world is before
    assert result.draws == ()
    assert engine.world.minutes_remaining == START_MINUTES


@pytest.mark.parametrize(
    "line", ["", "dance", "help", "look", "inventory", "status", "quit"]
)
def test_non_turn_inputs_consume_no_rng(line: str) -> None:
    engine = make_engine()
    result = engine.submit(line)
    assert result.draws == ()
    assert engine.draw_count == 0
    assert engine.world.minutes_remaining == START_MINUTES


# --- verified seed-42 sequence ---------------------------------------------


def test_seed_42_wait_sequence_is_exact() -> None:
    engine = make_engine()
    expected = [
        ("STIRRING", None, (), ("TURN_END",)),
        ("PROWLING", Room.RECEPTION, (Draw("room", 2),), ("TURN_END",)),
        (
            "PROWLING",
            Room.LAUNDRY,
            (Draw("d6", 1), Draw("room", 0)),
            ("TURN_END", "ROLL_1"),
        ),
        (
            "PROWLING",
            Room.ROOF,
            (Draw("d6", 3), Draw("room", 0)),
            ("TURN_END", "ROLL_3"),
        ),
        ("RETREAT", None, (Draw("d6", 6),), ("TURN_END", "ROLL_6")),
        ("GONE", None, (), ("TURN_END",)),
    ]

    for turn, (state, neighbor, draws, emitted) in enumerate(
        expected, start=1
    ):
        result = engine.submit("wait")
        assert result.kind == "turn"
        assert result.dfa_state == state
        assert result.world.neighbor_room is neighbor
        assert result.draws == draws
        assert result.emitted == emitted
        assert result.world.minutes_remaining == (
            START_MINUTES - turn * EXPLORATION_MINUTES
        )

    assert engine.terminal is True
    assert engine.world.outcome is Outcome.PLAYING
    assert engine.draw_count == 6


def test_gone_does_not_end_the_run() -> None:
    engine = make_engine()
    drive_to_gone(engine)
    before = engine.world.minutes_remaining

    result = engine.submit("wait")

    assert result.kind == "turn"
    assert result.dfa_state == "GONE"
    assert engine.terminal is True
    assert result.world.minutes_remaining == before - EXPLORATION_MINUTES
    assert result.world.outcome is Outcome.PLAYING
    assert result.world.neighbor_room is None


# --- countdown and ending ---------------------------------------------------


def test_timeout_with_three_objectives_is_victory() -> None:
    world = world_with(
        minutes_remaining=3,
        door=SurfaceState.BARRICADED,
        window=SurfaceState.BARRICADED,
        ladder=LadderState.BROKEN,
    )
    engine = make_engine(world=world)

    result = engine.submit("wait")

    assert result.kind == "turn"
    assert result.world.minutes_remaining == 0
    assert result.world.security_rating == 3
    assert result.world.outcome is Outcome.VICTORY
    assert engine.game_over is True


def test_timeout_with_two_objectives_is_defeat() -> None:
    world = world_with(
        minutes_remaining=3,
        door=SurfaceState.BARRICADED,
        window=SurfaceState.BARRICADED,
    )
    engine = make_engine(world=world)

    result = engine.submit("wait")

    assert result.world.minutes_remaining == 0
    assert result.world.security_rating == 2
    assert result.world.outcome is Outcome.DEFEAT


def test_timeout_clamps_the_countdown_at_zero() -> None:
    engine = make_engine(world=world_with(minutes_remaining=1))
    result = engine.submit("wait")
    assert result.world.minutes_remaining == 0
    assert result.world.outcome is Outcome.DEFEAT


def test_game_over_gates_gameplay() -> None:
    world = world_with(minutes_remaining=0, outcome=Outcome.DEFEAT)
    engine = make_engine(world=world)

    result = engine.submit("wait")

    assert result.kind == "terminal"
    assert result.message == "error: the game is over"
    assert result.world is world
    assert result.draws == ()
    assert engine.world is world


@pytest.mark.parametrize("line", GAMEPLAY_LINES)
def test_game_over_blocks_every_gameplay_command(line: str) -> None:
    world = world_with(minutes_remaining=0, outcome=Outcome.DEFEAT)
    engine = make_engine(world=world)
    state = engine.dfa_state
    draws = engine.draw_count

    result = engine.submit(line)

    assert result.kind == "terminal"
    assert result.world is world
    assert result.dfa_state == state
    assert result.emitted == ()
    assert result.draws == ()
    assert engine.draw_count == draws


@pytest.mark.parametrize(
    "line,kind,info",
    [
        ("help", "info", "help"),
        ("look", "info", "look"),
        ("inventory", "info", "inventory"),
        ("status", "info", "status"),
        ("quit", "quit", None),
        ("", "empty", None),
        ("dance", "rejected", None),
        ("go kitchen", "rejected", None),
    ],
)
def test_game_over_allows_non_gameplay_inputs(
    line: str, kind: str, info: str | None
) -> None:
    world = world_with(minutes_remaining=0, outcome=Outcome.DEFEAT)
    engine = make_engine(world=world)

    result = engine.submit(line)

    assert result.kind == kind
    assert result.world is world
    assert result.emitted == ()
    assert result.draws == ()
    if info is not None:
        assert result.info == info


@pytest.mark.parametrize(
    "state,expected",
    [
        ("ASLEEP", False),
        ("PROWLING", False),
        ("RETREAT", False),
        ("GONE", True),
    ],
)
def test_terminal_flag_mirrors_the_dfa(state: str, expected: bool) -> None:
    engine = make_engine(dfa_state=state)
    assert engine.terminal is expected
    assert engine.terminal is MACHINE.is_terminal(state)


# --- RNG ordering -----------------------------------------------------------


def test_roll_5_draws_the_d6_before_the_room() -> None:
    engine = make_engine(seed=6, dfa_state="DECIDING")
    result = engine.submit("wait")
    assert engine.dfa_state == "PROWLING"
    assert engine.world.neighbor_room is Room.ROOF
    assert result.draws == (Draw("d6", 5), Draw("room", 1))
    assert engine.draw_count == 2


def test_a_d6_turn_also_draws_a_room_when_prowling() -> None:
    engine = make_engine(seed=42)
    engine.submit("wait")
    engine.submit("wait")
    result = engine.submit("wait")
    assert engine.dfa_state == "PROWLING"
    assert result.draws == (Draw("d6", 1), Draw("room", 0))
    assert engine.draw_count == 3


@pytest.mark.parametrize(
    "line",
    [
        "go roof",
        "take mop",
        "talk calm",
        "use mop on door",
        "use screwdriver on ladder",
        "engage",
        "flee laundry",
    ],
)
def test_rejected_actions_consume_no_rng(line: str) -> None:
    engine = make_engine()
    result = engine.submit(line)
    assert result.kind == "rejected"
    assert result.draws == ()
    assert engine.draw_count == 0
    assert engine.world.minutes_remaining == START_MINUTES


# --- Neighbor movement ------------------------------------------------------


def test_prowling_from_outside_uses_all_common_rooms() -> None:
    engine = make_engine(seed=42, dfa_state="DECIDING")
    result = engine.submit("wait")
    assert engine.dfa_state == "PROWLING"
    assert engine.world.neighbor_room is Room.LAUNDRY
    assert result.draws == (Draw("d6", 5), Draw("room", 0))
    assert engine.draw_count == 2


def test_prowling_turn_moves_even_when_already_prowling() -> None:
    world = world_with(
        player_room=Room.RECEPTION,
        neighbor_room=Room.ROOF,
    )
    engine = make_engine(seed=42, world=world, dfa_state="PROWLING")
    result = engine.submit("take mop")
    assert engine.dfa_state == "PROWLING"
    assert engine.world.neighbor_room is Room.LAUNDRY
    assert result.draws == (Draw("d6", 5), Draw("room", 0))
    assert Item.MOP in engine.world.inventory


@pytest.mark.parametrize(
    "current,player_room,candidates",
    [
        (None, Room.APARTMENT, COMMON_ROOMS),
        (Room.LAUNDRY, Room.APARTMENT, (Room.ROOF, Room.RECEPTION)),
        (Room.LAUNDRY, Room.ROOF, (Room.RECEPTION,)),
        (Room.ROOF, Room.LAUNDRY, (Room.JANITOR,)),
        (Room.RECEPTION, Room.LAUNDRY, (Room.JANITOR,)),
        (Room.JANITOR, Room.APARTMENT, (Room.ROOF, Room.RECEPTION)),
    ],
)
def test_neighbor_room_candidates_exclude_the_player_room(
    current: Room | None,
    player_room: Room,
    candidates: tuple[Room, ...],
) -> None:
    assert (
        neighbor_room_candidates(current, player_room) == candidates
    )
    assert Room.APARTMENT not in candidates
    assert player_room not in candidates


def test_prowling_never_places_the_neighbor_in_the_apartment() -> None:
    for current in (None, *COMMON_ROOMS):
        assert Room.APARTMENT not in neighbor_room_candidates(
            current, Room.APARTMENT
        )


def test_prowling_never_places_the_neighbor_in_the_player_room() -> None:
    for current in (None, *COMMON_ROOMS):
        for player_room in COMMON_ROOMS:
            assert player_room not in neighbor_room_candidates(
                current, player_room
            )


# --- movement ---------------------------------------------------------------


@pytest.mark.parametrize("room", [Room.LAUNDRY, Room.JANITOR])
def test_go_adjacent_room(room: Room) -> None:
    engine = make_engine()
    result = engine.submit(f"go {room.value}")
    assert result.kind == "turn"
    assert engine.world.player_room is room
    assert engine.world.minutes_remaining == (
        START_MINUTES - EXPLORATION_MINUTES
    )
    assert "PLAYER_NOISE" in result.emitted


@pytest.mark.parametrize("line", ["go roof", "go reception", "go apartment"])
def test_go_non_adjacent_or_same_room_is_rejected(line: str) -> None:
    engine = make_engine()
    result = engine.submit(line)
    assert result.kind == "rejected"
    assert result.message == "error: there is no exit that way"
    assert engine.world.minutes_remaining == START_MINUTES


def test_barricaded_door_blocks_leaving() -> None:
    engine = make_engine(world=world_with(door=SurfaceState.BARRICADED))
    result = engine.submit("go laundry")
    assert result.kind == "rejected"
    assert result.message == "error: the door is blocked"
    assert engine.world.player_room is Room.APARTMENT
    assert engine.world.minutes_remaining == START_MINUTES


def test_barricaded_door_blocks_entering() -> None:
    engine = make_engine(
        world=world_with(
            player_room=Room.LAUNDRY, door=SurfaceState.BARRICADED
        )
    )
    result = engine.submit("go apartment")
    assert result.kind == "rejected"
    assert result.message == "error: the door is blocked"


# --- taking items -----------------------------------------------------------


def test_take_moves_an_item_into_inventory() -> None:
    engine = make_engine(world=world_with(player_room=Room.RECEPTION))
    result = engine.submit("take mop")
    assert result.kind == "turn"
    assert engine.world.inventory == frozenset({Item.MOP})
    assert Item.MOP not in engine.world.room_items[Room.RECEPTION]
    assert engine.world.minutes_remaining == (
        START_MINUTES - EXPLORATION_MINUTES
    )


def test_taking_panels_adds_a_barricade_resource() -> None:
    engine = make_engine(world=world_with(player_room=Room.LAUNDRY))
    engine.submit("take panels")
    assert engine.world.barricade_resources == 2


def test_taking_the_couch_does_not_add_a_resource() -> None:
    engine = make_engine()
    engine.submit("take couch")
    assert engine.world.barricade_resources == 1


def test_taking_an_absent_item_is_rejected() -> None:
    engine = make_engine()
    result = engine.submit("take mop")
    assert result.kind == "rejected"
    assert result.message == "error: there is no mop here"
    assert engine.world.minutes_remaining == START_MINUTES


def test_take_duct_tape_spaced_alias_picks_up_item() -> None:
    engine = make_engine(world=world_with(player_room=Room.JANITOR))
    result = engine.submit("take duct tape")
    assert result.kind == "turn"
    assert result.effect is not None
    assert result.effect.kind == "took"
    assert engine.world.inventory == frozenset({Item.DUCT_TAPE})
    assert Item.DUCT_TAPE not in engine.world.room_items[Room.JANITOR]


def test_take_duct_tape_allows_spear_crafting() -> None:
    engine = make_engine(
        world=carrying(
            Item.MOP, Item.KNIFE, player_room=Room.JANITOR
        )
    )
    engine.submit("take duct tape")
    result = engine.submit("craft spear")
    assert result.kind == "turn"
    assert result.effect is not None
    assert result.effect.kind == "crafted_spear"
    assert engine.world.inventory == frozenset({Item.SPEAR})


def test_taking_the_same_item_twice_is_rejected() -> None:
    engine = make_engine(world=world_with(player_room=Room.RECEPTION))
    engine.submit("take mop")
    result = engine.submit("take mop")
    assert result.kind == "rejected"
    assert result.message == "error: there is no mop here"
    assert engine.world.minutes_remaining == (
        START_MINUTES - EXPLORATION_MINUTES
    )


# --- taking installed barricades back --------------------------------------


def test_take_couch_back_from_the_door() -> None:
    world = world_without(
        Room.APARTMENT,
        Item.COUCH,
        door=SurfaceState.BARRICADED,
        barricade_resources=0,
    )
    engine = make_engine(world=world)

    result = engine.submit("take couch")

    assert result.kind == "turn"
    assert engine.world.door is SurfaceState.OPEN
    assert engine.world.inventory == frozenset({Item.COUCH})
    assert engine.world.barricade_resources == 1
    assert engine.world.minutes_remaining == (
        START_MINUTES - EXPLORATION_MINUTES
    )
    assert Objective.DOOR_BARRICADED not in engine.world.objectives
    assert result.emitted[0] == "PLAYER_NOISE"
    assert result.effect is not None
    assert result.effect.kind == "took_back"
    assert result.effect.detail == "couch"


def test_take_barricade_back_from_the_window() -> None:
    world = world_without(
        Room.LAUNDRY,
        Item.PANELS,
        window=SurfaceState.BARRICADED,
        barricade_resources=1,
    )
    engine = make_engine(world=world)

    result = engine.submit("take barricade")

    assert result.kind == "turn"
    assert engine.world.window is SurfaceState.SECURED
    assert engine.world.inventory == frozenset({Item.PANELS})
    assert engine.world.barricade_resources == 2
    assert engine.world.minutes_remaining == (
        START_MINUTES - EXPLORATION_MINUTES
    )
    assert Objective.WINDOW_BARRICADED not in engine.world.objectives
    assert result.effect is not None
    assert result.effect.kind == "took_back"
    assert result.effect.detail == "panels"


def test_take_panels_back_from_the_window() -> None:
    world = world_without(
        Room.LAUNDRY,
        Item.PANELS,
        window=SurfaceState.BARRICADED,
        barricade_resources=1,
    )
    engine = make_engine(world=world)

    result = engine.submit("take panels")

    assert result.kind == "turn"
    assert engine.world.window is SurfaceState.SECURED
    assert engine.world.inventory == frozenset({Item.PANELS})


def test_take_back_requires_the_apartment() -> None:
    world = world_without(
        Room.APARTMENT,
        Item.COUCH,
        player_room=Room.LAUNDRY,
        door=SurfaceState.BARRICADED,
        barricade_resources=0,
    )
    engine = make_engine(world=world)

    result = engine.submit("take couch")

    assert result.kind == "rejected"
    assert result.message == "error: there is no couch here"
    assert engine.world.door is SurfaceState.BARRICADED
    assert engine.world.minutes_remaining == START_MINUTES


def test_take_back_then_use_again() -> None:
    world = world_without(
        Room.APARTMENT,
        Item.COUCH,
        door=SurfaceState.BARRICADED,
        barricade_resources=0,
    )
    engine = make_engine(world=world)

    engine.submit("take couch")
    result = engine.submit("use couch on door")

    assert result.kind == "turn"
    assert engine.world.door is SurfaceState.BARRICADED
    assert engine.world.barricade_resources == 0


def test_take_back_is_limited_to_couch_and_barricade() -> None:
    engine = make_engine(world=world_with(ladder=LadderState.BROKEN))

    result = engine.submit("take screwdriver")

    assert result.kind == "rejected"
    assert result.message == "error: there is no screwdriver here"


# --- the canonical use effects ---------------------------------------------


def test_use_couch_on_door() -> None:
    engine = make_engine()
    result = engine.submit("use couch on door")
    assert result.kind == "turn"
    assert engine.world.door is SurfaceState.BARRICADED
    assert Item.COUCH not in engine.world.room_items[Room.APARTMENT]
    assert Item.COUCH not in engine.world.inventory
    assert engine.world.barricade_resources == 0
    assert Objective.DOOR_BARRICADED in engine.world.objectives
    assert result.emitted[0] == "PLAYER_NOISE"


def test_use_couch_from_inventory() -> None:
    world = world_without(
        Room.APARTMENT,
        Item.COUCH,
        inventory=frozenset({Item.COUCH}),
    )
    engine = make_engine(world=world)
    result = engine.submit("use couch on door")
    assert result.kind == "turn"
    assert engine.world.door is SurfaceState.BARRICADED
    assert engine.world.inventory == frozenset()
    assert engine.world.barricade_resources == 0


def test_use_couch_on_an_already_barricaded_door() -> None:
    engine = make_engine(world=world_with(door=SurfaceState.BARRICADED))
    result = engine.submit("use couch on door")
    assert result.kind == "rejected"
    assert result.message == "error: the door is already barricaded"


def test_use_couch_from_the_wrong_room() -> None:
    engine = make_engine(world=world_with(player_room=Room.LAUNDRY))
    result = engine.submit("use couch on door")
    assert result.kind == "rejected"
    assert result.message == "error: you must be in the apartment"


def test_use_couch_without_materials() -> None:
    engine = make_engine(world=world_with(barricade_resources=0))
    result = engine.submit("use couch on door")
    assert result.kind == "rejected"
    assert result.message == "error: you have no barricade materials"


def test_use_panels_on_window() -> None:
    world = world_without(
        Room.LAUNDRY,
        Item.PANELS,
        inventory=frozenset({Item.PANELS}),
        barricade_resources=2,
    )
    engine = make_engine(world=world)
    result = engine.submit("use panels on window")
    assert result.kind == "turn"
    assert engine.world.window is SurfaceState.BARRICADED
    assert engine.world.inventory == frozenset()
    assert engine.world.barricade_resources == 1
    assert Objective.WINDOW_BARRICADED in engine.world.objectives
    assert result.emitted[0] == "PLAYER_NOISE"


def test_use_panels_not_carried() -> None:
    engine = make_engine(world=world_with(barricade_resources=2))
    result = engine.submit("use panels on window")
    assert result.kind == "rejected"
    assert result.message == "error: you do not have the panels"


def test_use_panels_from_the_wrong_room() -> None:
    world = world_without(
        Room.LAUNDRY,
        Item.PANELS,
        inventory=frozenset({Item.PANELS}),
        barricade_resources=2,
        player_room=Room.LAUNDRY,
    )
    engine = make_engine(world=world)
    result = engine.submit("use panels on window")
    assert result.kind == "rejected"
    assert result.message == "error: you must be in the apartment"


def test_use_panels_on_an_already_barricaded_window() -> None:
    world = world_without(
        Room.LAUNDRY,
        Item.PANELS,
        inventory=frozenset({Item.PANELS}),
        barricade_resources=2,
        window=SurfaceState.BARRICADED,
    )
    engine = make_engine(world=world)
    result = engine.submit("use panels on window")
    assert result.kind == "rejected"
    assert result.message == "error: the window is already barricaded"


def test_use_panels_without_materials() -> None:
    world = world_without(
        Room.LAUNDRY,
        Item.PANELS,
        inventory=frozenset({Item.PANELS}),
        barricade_resources=0,
    )
    engine = make_engine(world=world)
    result = engine.submit("use panels on window")
    assert result.kind == "rejected"
    assert result.message == "error: you have no barricade materials"


def test_use_screwdriver_breaks_the_ladder_and_keeps_the_tool() -> None:
    world = world_without(
        Room.ROOF,
        Item.SCREWDRIVER,
        player_room=Room.ROOF,
        inventory=frozenset({Item.SCREWDRIVER}),
    )
    engine = make_engine(world=world)
    result = engine.submit("use screwdriver on ladder")
    assert result.kind == "turn"
    assert engine.world.ladder is LadderState.BROKEN
    assert engine.world.inventory == frozenset({Item.SCREWDRIVER})
    assert engine.world.barricade_resources == 1
    assert Objective.FIRE_ESCAPE_BROKEN in engine.world.objectives
    assert engine.world.security_rating == 1
    assert result.emitted[0] == "PLAYER_NOISE"


def test_use_screwdriver_twice_is_rejected() -> None:
    world = world_without(
        Room.ROOF,
        Item.SCREWDRIVER,
        player_room=Room.ROOF,
        inventory=frozenset({Item.SCREWDRIVER}),
    )
    engine = make_engine(world=world)
    engine.submit("use screwdriver on ladder")
    result = engine.submit("use screwdriver on ladder")
    assert result.kind == "rejected"
    assert result.message == "error: the ladder is already broken"
    assert engine.world.minutes_remaining == (
        START_MINUTES - EXPLORATION_MINUTES
    )


def test_use_screwdriver_from_the_wrong_room() -> None:
    world = world_without(
        Room.ROOF,
        Item.SCREWDRIVER,
        inventory=frozenset({Item.SCREWDRIVER}),
    )
    engine = make_engine(world=world)
    result = engine.submit("use screwdriver on ladder")
    assert result.kind == "rejected"
    assert result.message == "error: you must be on the roof"


def test_use_screwdriver_without_the_tool() -> None:
    engine = make_engine(world=world_with(player_room=Room.ROOF))
    result = engine.submit("use screwdriver on ladder")
    assert result.kind == "rejected"
    assert result.message == "error: you do not have the screwdriver"


@pytest.mark.parametrize(
    "line",
    [
        "use mop on door",
        "use couch on window",
        "use screwdriver on door",
        "use knife on ladder",
    ],
)
def test_use_with_a_wrong_pair_is_rejected(line: str) -> None:
    engine = make_engine()
    result = engine.submit(line)
    assert result.kind == "rejected"
    assert result.message == "error: that does not work"


# --- crafting ---------------------------------------------------------------


def test_craft_spear_consumes_the_ingredients() -> None:
    world = carrying(Item.MOP, Item.KNIFE, Item.DUCT_TAPE)
    engine = make_engine(world=world)

    result = engine.submit("craft spear")

    assert result.kind == "turn"
    assert result.effect is not None
    assert result.effect.kind == "crafted_spear"
    assert engine.world.inventory == frozenset({Item.SPEAR})
    assert engine.world.minutes_remaining == (
        START_MINUTES - EXPLORATION_MINUTES
    )
    assert result.emitted[0] == "PLAYER_NOISE"
    assert Objective.SPEAR_BUILT in engine.world.objectives
    assert engine.world.security_rating == 1


def test_craft_spear_requires_every_ingredient() -> None:
    world = carrying(Item.MOP, Item.KNIFE)
    engine = make_engine(world=world)

    result = engine.submit("craft spear")

    assert result.kind == "rejected"
    assert result.message == (
        "error: you need a mop, knife, and duct tape"
    )
    assert engine.world.inventory == frozenset({Item.MOP, Item.KNIFE})
    assert engine.world.minutes_remaining == START_MINUTES
    assert engine.draw_count == 0


def test_craft_spear_rejects_an_existing_spear() -> None:
    world = carrying(
        Item.SPEAR, Item.MOP, Item.KNIFE, Item.DUCT_TAPE
    )
    engine = make_engine(world=world)

    result = engine.submit("craft spear")

    assert result.kind == "rejected"
    assert result.message == "error: you already have a spear"
    assert engine.world.minutes_remaining == START_MINUTES


def test_craft_spear_is_blocked_during_an_encounter() -> None:
    world = encounter_world(Item.MOP, Item.KNIFE, Item.DUCT_TAPE)
    engine = make_engine(world=world, dfa_state="PROWLING")

    result = engine.submit("craft spear")

    assert result.kind == "rejected"
    assert result.message == "error: deal with the neighbor first"
    assert engine.world.inventory == frozenset(
        {Item.MOP, Item.KNIFE, Item.DUCT_TAPE}
    )
    assert engine.draw_count == 0


# --- talking ----------------------------------------------------------------


def test_talk_without_the_neighbor_is_rejected() -> None:
    engine = make_engine()
    result = engine.submit("talk calm")
    assert result.kind == "rejected"
    assert result.message == "error: there is no one to talk to"
    assert engine.world.minutes_remaining == START_MINUTES
    assert engine.draw_count == 0
    assert engine.world.recruitment == Recruitment()


def test_talk_with_the_neighbor_present_but_not_subdued_is_rejected() -> None:
    engine = make_engine(world=world_with(neighbor_room=Room.APARTMENT))
    result = engine.submit("talk calm")
    assert result.kind == "rejected"
    assert result.message == "error: subdue the neighbor first"
    assert engine.world.minutes_remaining == START_MINUTES
    assert engine.draw_count == 0


def test_talk_is_rejected_during_a_hostile_encounter() -> None:
    engine = make_engine(
        world=encounter_world(), dfa_state="PROWLING"
    )
    result = engine.submit("talk calm")
    assert result.kind == "rejected"
    assert result.message == "error: subdue the neighbor first"
    assert engine.world.minutes_remaining == START_MINUTES
    assert engine.draw_count == 0


def test_talk_advances_the_dialogue_dfa() -> None:
    engine = make_engine(world=subdued_world(), dfa_state="PROWLING")

    result = engine.submit("talk apologize")

    assert result.kind == "turn"
    assert result.world.recruitment.disposition is Disposition.GUARDED
    assert result.world.recruitment.talks == 1
    assert result.world.minutes_remaining == (
        START_MINUTES - ENCOUNTER_MINUTES
    )
    assert result.emitted == ()
    assert result.draws == ()
    assert result.effect is not None
    assert result.effect.kind == "talk_advanced"
    assert result.effect.detail == "GUARDED"
    assert engine.draw_count == 0


def test_talk_stalls_on_a_neutral_approach() -> None:
    engine = make_engine(world=subdued_world(), dfa_state="PROWLING")

    result = engine.submit("talk calm")

    assert result.kind == "turn"
    assert result.world.recruitment.disposition is Disposition.HOSTILE
    assert result.world.minutes_remaining == (
        START_MINUTES - ENCOUNTER_MINUTES
    )
    assert result.effect is not None
    assert result.effect.kind == "talk_stalled"
    assert result.effect.detail == "HOSTILE"


def test_talk_regresses_on_a_threat() -> None:
    engine = make_engine(
        world=subdued_world(disposition=Disposition.GUARDED),
        dfa_state="PROWLING",
    )

    result = engine.submit("talk threaten")

    assert result.kind == "turn"
    assert result.world.recruitment.disposition is Disposition.HOSTILE
    assert result.effect is not None
    assert result.effect.kind == "talk_regressed"
    assert result.effect.detail == "HOSTILE"


def test_five_successful_talks_recruit_the_neighbor() -> None:
    engine = make_engine(world=subdued_world(), dfa_state="PROWLING")

    for line in (
        "talk apologize",
        "talk calm",
        "talk reason",
        "talk calm",
        "talk apologize",
    ):
        result = engine.submit(line)

    assert result.kind == "turn"
    assert result.world.recruitment.disposition is Disposition.RECRUITED
    assert result.world.recruitment.recruited is True
    assert result.world.encounter is None
    assert result.world.neighbor_room is Room.APARTMENT
    assert Objective.NEIGHBOR_RECRUITED in result.world.objectives
    assert result.effect is not None
    assert result.effect.kind == "recruited"
    assert result.world.minutes_remaining == (
        START_MINUTES - 5 * ENCOUNTER_MINUTES
    )
    assert engine.draw_count == 0


def test_talk_can_expire_the_countdown() -> None:
    engine = make_engine(
        world=subdued_world(minutes_remaining=1),
        dfa_state="PROWLING",
    )

    result = engine.submit("talk apologize")

    assert result.world.minutes_remaining == 0
    assert result.world.outcome is Outcome.DEFEAT


def test_engage_is_rejected_once_subdued() -> None:
    engine = make_engine(world=subdued_world(), dfa_state="PROWLING")

    result = engine.submit("engage")

    assert result.kind == "rejected"
    assert result.message == "error: the neighbor is already subdued"
    assert engine.draw_count == 0


def test_talk_after_recruitment_is_rejected() -> None:
    world = replace(
        world_with(
            player_room=Room.APARTMENT,
            neighbor_room=Room.APARTMENT,
        ),
        recruitment=Recruitment(
            engagement_won=True, disposition=Disposition.RECRUITED
        ),
    )
    engine = make_engine(world=world, dfa_state="PROWLING")

    result = engine.submit("talk calm")

    assert result.kind == "rejected"
    assert result.message == "error: the neighbor is already on your side"


# --- encounters -------------------------------------------------------------


def test_entering_an_occupied_room_starts_an_encounter() -> None:
    world = world_with(player_room=Room.APARTMENT, neighbor_room=Room.LAUNDRY)
    engine = make_engine(world=world, dfa_state="PROWLING")

    result = engine.submit("go laundry")

    assert result.kind == "turn"
    assert result.world.encounter == Encounter(
        room=Room.LAUNDRY, origin=Room.APARTMENT
    )
    assert result.world.player_room is Room.LAUNDRY
    assert result.world.neighbor_room is Room.LAUNDRY
    assert result.world.minutes_remaining == (
        START_MINUTES - EXPLORATION_MINUTES
    )
    assert result.emitted == ()
    assert result.draws == ()
    assert engine.dfa_state == "PROWLING"
    assert engine.draw_count == 0


def test_entering_an_unoccupied_room_does_not_start_an_encounter() -> None:
    world = world_with(player_room=Room.APARTMENT, neighbor_room=Room.ROOF)
    engine = make_engine(world=world, dfa_state="PROWLING")

    result = engine.submit("go laundry")

    assert result.world.encounter is None
    assert "PLAYER_NOISE" in result.emitted


def test_an_encounter_blocks_other_actions() -> None:
    engine = make_engine(
        world=encounter_world(), dfa_state="PROWLING"
    )
    before = engine.world

    result = engine.submit("take mop")

    assert result.kind == "rejected"
    assert result.message == "error: deal with the neighbor first"
    assert result.world is before
    assert engine.draw_count == 0


def test_engage_win_subdues_the_neighbor() -> None:
    engine = make_engine(
        seed=42, world=encounter_world(), dfa_state="PROWLING"
    )

    result = engine.submit("engage")

    assert result.kind == "turn"
    assert result.draws == (Draw("d20", 15),)
    assert result.world.encounter is not None
    assert result.world.encounter.phase is EncounterPhase.SUBDUED
    assert result.world.neighbor_room is Room.LAUNDRY
    assert result.world.player_room is Room.LAUNDRY
    assert result.world.recruitment.engagement_won is True
    assert result.world.recruitment.disposition is Disposition.HOSTILE
    assert result.world.minutes_remaining == (
        START_MINUTES - ENCOUNTER_MINUTES
    )
    assert result.emitted == ()
    assert engine.dfa_state == "PROWLING"
    assert engine.draw_count == 1


def test_engage_loss_costs_time_and_returns_the_player() -> None:
    engine = make_engine(
        seed=3, world=encounter_world(), dfa_state="PROWLING"
    )

    result = engine.submit("engage")

    assert result.kind == "turn"
    assert result.draws == (Draw("d20", 3), Draw("loss", 10))
    assert result.world.encounter is None
    assert result.world.player_room is Room.APARTMENT
    assert result.world.neighbor_room is Room.LAUNDRY
    assert result.world.minutes_remaining == START_MINUTES - 10
    assert result.emitted == ()
    assert engine.draw_count == 2


def test_mop_bonus_turns_a_near_miss_into_a_win() -> None:
    engine = make_engine(
        seed=7,
        world=encounter_world(Item.MOP),
        dfa_state="PROWLING",
    )

    result = engine.submit("engage")

    assert result.draws == (Draw("d20", 8),)
    assert result.world.encounter is not None
    assert result.world.encounter.phase is EncounterPhase.SUBDUED
    assert result.world.neighbor_room is Room.LAUNDRY


def test_item_bonuses_do_not_stack() -> None:
    engine = make_engine(
        seed=3,
        world=encounter_world(Item.MOP, Item.SPEAR),
        dfa_state="PROWLING",
    )

    result = engine.submit("engage")

    # Highest bonus is the spear's +5: 3 + 5 = 8, a loss. Stacking would be 10.
    assert result.draws == (Draw("d20", 3), Draw("loss", 10))
    assert result.world.encounter is None
    assert result.world.player_room is Room.APARTMENT


def test_spear_bonus_can_win_an_engagement() -> None:
    engine = make_engine(
        seed=99,
        world=encounter_world(Item.SPEAR),
        dfa_state="PROWLING",
    )

    result = engine.submit("engage")

    assert result.draws == (Draw("d20", 6),)
    assert result.world.encounter is not None
    assert result.world.encounter.phase is EncounterPhase.SUBDUED
    assert result.world.neighbor_room is Room.LAUNDRY


def test_flee_moves_the_player_and_ends_the_encounter() -> None:
    engine = make_engine(
        seed=3, world=encounter_world(), dfa_state="PROWLING"
    )

    result = engine.submit("flee reception")

    assert result.kind == "turn"
    assert result.draws == (Draw("flee", 2),)
    assert result.world.encounter is None
    assert result.world.player_room is Room.RECEPTION
    assert result.world.neighbor_room is Room.LAUNDRY
    assert result.world.minutes_remaining == START_MINUTES - 2
    assert result.emitted == ()
    assert engine.draw_count == 1


def test_flee_can_cost_three_minutes() -> None:
    engine = make_engine(
        seed=1, world=encounter_world(), dfa_state="PROWLING"
    )

    result = engine.submit("flee roof")

    assert result.draws == (Draw("flee", 3),)
    assert result.world.player_room is Room.ROOF
    assert result.world.minutes_remaining == START_MINUTES - 3


def test_fleeing_a_subdued_encounter_preserves_the_win() -> None:
    engine = make_engine(
        seed=3, world=subdued_world(), dfa_state="PROWLING"
    )

    result = engine.submit("flee reception")

    assert result.world.encounter is None
    assert result.world.recruitment.engagement_won is True
    assert result.world.player_room is Room.RECEPTION
    assert result.world.neighbor_room is Room.LAUNDRY

    result = engine.submit("go laundry")

    assert result.world.encounter is not None
    assert result.world.encounter.phase is EncounterPhase.SUBDUED


def test_recruited_neighbor_does_not_start_encounters() -> None:
    world = replace(
        world_with(
            player_room=Room.APARTMENT,
            neighbor_room=Room.APARTMENT,
        ),
        recruitment=Recruitment(
            engagement_won=True, disposition=Disposition.RECRUITED
        ),
    )
    engine = make_engine(world=world, dfa_state="PROWLING")

    result = engine.submit("go laundry")

    assert result.kind == "turn"
    assert result.world.encounter is None
    assert result.world.player_room is Room.LAUNDRY
    assert result.world.neighbor_room is Room.APARTMENT


def test_recruited_neighbor_never_moves_again() -> None:
    world = replace(
        world_with(
            player_room=Room.APARTMENT,
            neighbor_room=Room.APARTMENT,
        ),
        recruitment=Recruitment(
            engagement_won=True, disposition=Disposition.RECRUITED
        ),
    )
    engine = make_engine(world=world, dfa_state="PROWLING")

    for line in ("wait", "wait", "go laundry", "wait"):
        result = engine.submit(line)
        assert result.kind == "turn"
        assert result.world.neighbor_room is Room.APARTMENT


def test_flee_to_a_non_adjacent_room_is_rejected() -> None:
    engine = make_engine(
        world=encounter_world(), dfa_state="PROWLING"
    )

    result = engine.submit("flee janitor")

    assert result.kind == "rejected"
    assert result.message == "error: there is no exit that way"
    assert engine.world.encounter is not None
    assert engine.draw_count == 0


def test_flee_through_a_barricaded_door_is_rejected() -> None:
    engine = make_engine(
        world=encounter_world(door=SurfaceState.BARRICADED),
        dfa_state="PROWLING",
    )

    result = engine.submit("flee apartment")

    assert result.kind == "rejected"
    assert result.message == "error: the door is blocked"
    assert engine.world.encounter is not None


def test_engage_outside_an_encounter_is_rejected() -> None:
    engine = make_engine()
    result = engine.submit("engage")
    assert result.kind == "rejected"
    assert result.message == "error: there is no one to engage"


def test_flee_outside_an_encounter_is_rejected() -> None:
    engine = make_engine()
    result = engine.submit("flee laundry")
    assert result.kind == "rejected"
    assert result.message == "error: there is nothing to flee from"


def test_an_encounter_round_can_expire_the_countdown() -> None:
    engine = make_engine(
        seed=42,
        world=encounter_world(minutes_remaining=1),
        dfa_state="PROWLING",
    )

    result = engine.submit("engage")

    assert result.world.minutes_remaining == 0
    assert result.world.outcome is Outcome.DEFEAT
    assert engine.game_over is True


def test_an_encounter_loss_can_expire_the_countdown() -> None:
    engine = make_engine(
        seed=3,
        world=encounter_world(minutes_remaining=1),
        dfa_state="PROWLING",
    )

    result = engine.submit("engage")

    assert result.world.minutes_remaining == 0
    assert result.world.outcome is Outcome.DEFEAT


# --- observability ----------------------------------------------------------


@pytest.mark.parametrize(
    "state,label",
    [
        ("ASLEEP", "distant"),
        ("STIRRING", "distant"),
        ("PROWLING", "roaming"),
        ("RETREAT", "retreating"),
        ("GONE", "gone"),
    ],
)
def test_neighbor_observable(state: str, label: str) -> None:
    assert neighbor_observable(state, initial_world()) == label


def test_neighbor_observable_rejects_deciding() -> None:
    with pytest.raises(ValueError):
        neighbor_observable("DECIDING", initial_world())


def test_neighbor_observable_is_recruited_after_recruitment() -> None:
    world = replace(
        initial_world(),
        neighbor_room=Room.APARTMENT,
        recruitment=Recruitment(
            engagement_won=True, disposition=Disposition.RECRUITED
        ),
    )
    assert neighbor_observable("ASLEEP", world) == "recruited"


# --- immutability and determinism ------------------------------------------


def test_previous_world_snapshot_is_unchanged() -> None:
    engine = make_engine()
    before = engine.world
    result = engine.submit("wait")
    assert result.world is not before
    assert before.minutes_remaining == START_MINUTES
    assert before.neighbor_room is None
    assert engine.world.minutes_remaining == (
        START_MINUTES - EXPLORATION_MINUTES
    )


def test_rejected_action_returns_the_same_world() -> None:
    engine = make_engine()
    before = engine.world
    result = engine.submit("go roof")
    assert result.world is before
    assert engine.world is before


def _run_wait_script(seed: int) -> list[tuple[object, ...]]:
    engine = make_engine(seed=seed)
    results: list[tuple[object, ...]] = []
    for _ in range(5):
        result = engine.submit("wait")
        results.append(
            (
                result.kind,
                result.dfa_state,
                result.emitted,
                result.draws,
                result.world,
            )
        )
    return results


def test_same_seed_and_script_are_deterministic() -> None:
    assert _run_wait_script(42) == _run_wait_script(42)


def test_different_seed_changes_the_run() -> None:
    assert _run_wait_script(42) != _run_wait_script(43)
