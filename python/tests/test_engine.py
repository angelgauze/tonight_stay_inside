"""Tests for the Phase 4 game engine.

Covers dispatch, the exact turn pipeline, the seed-42 integration sequence,
deterministic room movement, the canonical ``use`` effects, terminal gating,
and the separation between the DFA's terminal states and the game outcome.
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
    probe_surface,
    surface_event,
    surface_state,
)
from tsi.fsm import load_default as load_machine
from tsi.world import (
    COMMON_ROOMS,
    Item,
    LadderState,
    Objective,
    Outcome,
    Recruitment,
    Room,
    Surface,
    SurfaceState,
    World,
    initial_world,
)


ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
MACHINE = load_machine(DATA)
GRAMMAR = load_grammar(DATA)

GAMEPLAY_LINES = [
    "wait",
    "go laundry",
    "take couch",
    "use couch on door",
    "use screwdriver on ladder",
    "talk",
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
    )


def world_with(**changes: object) -> World:
    return replace(initial_world(), **changes)


def world_without(room: Room, item: Item, **changes: object) -> World:
    room_items = dict(initial_world().room_items)
    room_items[room] = room_items[room] - {item}
    return replace(initial_world(), room_items=room_items, **changes)


def drive_to_inside(engine: Engine) -> None:
    for _ in range(5):
        result = engine.submit("wait")
        assert result.kind == "turn"
    assert engine.dfa_state == "INSIDE"


# --- construction and dispatch ---------------------------------------------


def test_default_engine_starts_from_the_slice_1_state() -> None:
    engine = Engine.from_default(DATA)
    assert engine.world == initial_world()
    assert engine.dfa_state == "ASLEEP"
    assert engine.seed == 42
    assert engine.terminal is False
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
    assert engine.world.turn == 0


def test_parse_error_is_rejected_without_a_turn() -> None:
    engine = make_engine()
    before = engine.world
    result = engine.submit("dance")
    assert result.kind == "rejected"
    assert result.message == "error: unknown command 'dance'"
    assert result.world is before
    assert result.draws == ()
    assert engine.world.turn == 0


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
    assert engine.world.turn == 0


def test_quit_is_not_a_turn() -> None:
    engine = make_engine()
    before = engine.world
    result = engine.submit("quit")
    assert result.kind == "quit"
    assert result.world is before
    assert result.draws == ()
    assert engine.world.turn == 0


@pytest.mark.parametrize(
    "line", ["", "dance", "help", "look", "inventory", "status", "quit"]
)
def test_non_turn_inputs_consume_no_rng(line: str) -> None:
    engine = make_engine()
    result = engine.submit(line)
    assert result.draws == ()
    assert engine.draw_count == 0
    assert engine.world.turn == 0


# --- verified seed-42 sequence ---------------------------------------------


def test_seed_42_wait_sequence_is_exact() -> None:
    engine = make_engine()
    expected = [
        ("STIRRING", (), ("TURN_END",)),
        ("PROWLING", (Draw("room", 2),), ("TURN_END",)),
        (
            "PROBING_DOOR",
            (Draw("d6", 1),),
            ("TURN_END", "ROLL_1"),
        ),
        ("BREAKING_IN", (), ("SURFACE_OPEN",)),
        ("INSIDE", (), ("SURFACE_OPEN",)),
    ]

    for turn, (state, draws, emitted) in enumerate(expected, start=1):
        result = engine.submit("wait")
        assert result.kind == "turn"
        assert result.dfa_state == state
        assert result.draws == draws
        assert result.emitted == emitted
        assert engine.world.turn == turn

    assert engine.terminal is True
    assert engine.world.neighbor_room is Room.APARTMENT
    assert engine.world.forced_surface is None
    assert engine.world.outcome is Outcome.PLAYING
    assert engine.draw_count == 2


def test_seed_42_sixth_wait_is_terminal_and_does_not_advance() -> None:
    engine = make_engine()
    drive_to_inside(engine)
    world = engine.world
    result = engine.submit("wait")
    assert result.kind == "terminal"
    assert result.message == "error: the game is over"
    assert result.world is world
    assert result.dfa_state == "INSIDE"
    assert result.emitted == ()
    assert result.draws == ()
    assert engine.world.turn == 5
    assert engine.draw_count == 2


# --- terminal gating --------------------------------------------------------


@pytest.mark.parametrize("line", GAMEPLAY_LINES)
def test_terminal_gate_blocks_gameplay(line: str) -> None:
    engine = make_engine()
    drive_to_inside(engine)
    world = engine.world
    state = engine.dfa_state
    draws = engine.draw_count

    result = engine.submit(line)

    assert result.kind == "terminal"
    assert result.terminal is True
    assert result.message == "error: the game is over"
    assert result.world is world
    assert result.dfa_state == state
    assert result.emitted == ()
    assert result.draws == ()
    assert engine.world is world
    assert engine.dfa_state == state
    assert engine.draw_count == draws
    assert engine.world.turn == 5


def test_terminal_gate_is_idempotent() -> None:
    engine = make_engine()
    drive_to_inside(engine)
    first = engine.submit("wait")
    second = engine.submit("wait")
    assert first.kind == second.kind == "terminal"
    assert first.world is second.world
    assert first.draws == second.draws == ()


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
def test_terminal_allows_non_gameplay_inputs(
    line: str, kind: str, info: str | None
) -> None:
    engine = make_engine()
    drive_to_inside(engine)
    world = engine.world
    state = engine.dfa_state
    draws = engine.draw_count

    result = engine.submit(line)

    assert result.kind == kind
    assert result.world is world
    assert result.dfa_state == state
    assert result.emitted == ()
    assert result.draws == ()
    assert engine.world is world
    assert engine.draw_count == draws
    if info is not None:
        assert result.info == info


def test_gone_is_terminal_and_keeps_outcome_playing() -> None:
    engine = make_engine(dfa_state="RETREAT")
    result = engine.submit("wait")
    assert result.kind == "turn"
    assert engine.dfa_state == "GONE"
    assert engine.terminal is True
    assert engine.world.turn == 1
    assert engine.draw_count == 0
    assert engine.world.outcome is Outcome.PLAYING
    assert engine.world.neighbor_room is None

    gated = engine.submit("wait")
    assert gated.kind == "terminal"
    assert engine.world.turn == 1
    assert engine.draw_count == 0


@pytest.mark.parametrize(
    "state,expected",
    [
        ("ASLEEP", False),
        ("PROWLING", False),
        ("BREAKING_IN", False),
        ("GONE", True),
        ("INSIDE", True),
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


def test_d6_probe_has_no_room_draw() -> None:
    engine = make_engine(seed=42)
    engine.submit("wait")
    engine.submit("wait")
    result = engine.submit("wait")
    assert engine.dfa_state == "PROBING_DOOR"
    assert result.draws == (Draw("d6", 1),)
    assert engine.draw_count == 2


@pytest.mark.parametrize(
    "line",
    [
        "go roof",
        "take mop",
        "talk",
        "use mop on door",
        "use screwdriver on ladder",
    ],
)
def test_rejected_actions_consume_no_rng(line: str) -> None:
    engine = make_engine()
    result = engine.submit(line)
    assert result.kind == "rejected"
    assert result.draws == ()
    assert engine.draw_count == 0
    assert engine.world.turn == 0


# --- Neighbor movement ------------------------------------------------------


def test_prowling_from_outside_uses_all_common_rooms() -> None:
    engine = make_engine(
        seed=42,
        world=world_with(door=SurfaceState.SECURED),
        dfa_state="PROBING_DOOR",
    )
    result = engine.submit("wait")
    assert engine.dfa_state == "PROWLING"
    assert engine.world.neighbor_room is Room.RECEPTION
    assert result.draws == (Draw("room", 2),)
    assert engine.draw_count == 1


def test_prowling_turn_moves_even_when_already_prowling() -> None:
    world = world_with(
        player_room=Room.RECEPTION,
        neighbor_room=Room.ROOF,
        door=SurfaceState.SECURED,
    )
    engine = make_engine(seed=42, world=world, dfa_state="PROWLING")
    result = engine.submit("take mop")
    assert engine.dfa_state == "PROWLING"
    assert engine.world.neighbor_room is Room.JANITOR
    assert result.draws == (Draw("room", 1),)
    assert Item.MOP in engine.world.inventory


@pytest.mark.parametrize(
    "current,candidates",
    [
        (None, COMMON_ROOMS),
        (Room.LAUNDRY, (Room.ROOF, Room.RECEPTION)),
        (Room.ROOF, (Room.LAUNDRY, Room.JANITOR)),
        (Room.RECEPTION, (Room.LAUNDRY, Room.JANITOR)),
        (Room.JANITOR, (Room.ROOF, Room.RECEPTION)),
    ],
)
def test_neighbor_room_candidates(
    current: Room | None, candidates: tuple[Room, ...]
) -> None:
    assert neighbor_room_candidates(current) == candidates
    assert Room.APARTMENT not in candidates


def test_prowling_never_places_the_neighbor_in_the_apartment() -> None:
    for current in (None, *COMMON_ROOMS):
        assert Room.APARTMENT not in neighbor_room_candidates(current)


def test_inside_places_the_neighbor_in_the_apartment() -> None:
    engine = make_engine(
        world=world_with(forced_surface=Surface.DOOR),
        dfa_state="BREAKING_IN",
    )
    engine.submit("wait")
    assert engine.dfa_state == "INSIDE"
    assert engine.world.neighbor_room is Room.APARTMENT


# --- movement ---------------------------------------------------------------


@pytest.mark.parametrize("room", [Room.LAUNDRY, Room.JANITOR])
def test_go_adjacent_room(room: Room) -> None:
    engine = make_engine()
    result = engine.submit(f"go {room.value}")
    assert result.kind == "turn"
    assert engine.world.player_room is room
    assert engine.world.turn == 1
    assert "PLAYER_NOISE" in result.emitted


@pytest.mark.parametrize("line", ["go roof", "go reception", "go apartment"])
def test_go_non_adjacent_or_same_room_is_rejected(line: str) -> None:
    engine = make_engine()
    result = engine.submit(line)
    assert result.kind == "rejected"
    assert result.message == "error: there is no exit that way"
    assert engine.world.turn == 0


def test_barricaded_door_blocks_leaving() -> None:
    engine = make_engine(world=world_with(door=SurfaceState.BARRICADED))
    result = engine.submit("go laundry")
    assert result.kind == "rejected"
    assert result.message == "error: the door is blocked"
    assert engine.world.player_room is Room.APARTMENT
    assert engine.world.turn == 0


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
    assert engine.world.turn == 1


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
    assert engine.world.turn == 0


def test_taking_the_same_item_twice_is_rejected() -> None:
    engine = make_engine(world=world_with(player_room=Room.RECEPTION))
    engine.submit("take mop")
    result = engine.submit("take mop")
    assert result.kind == "rejected"
    assert result.message == "error: there is no mop here"
    assert engine.world.turn == 1


# --- the three canonical use effects ---------------------------------------


def test_use_couch_on_door() -> None:
    engine = make_engine()
    result = engine.submit("use couch on door")
    assert result.kind == "turn"
    assert engine.world.door is SurfaceState.BARRICADED
    assert Item.COUCH not in engine.world.room_items[Room.APARTMENT]
    assert Item.COUCH not in engine.world.inventory
    assert engine.world.barricade_resources == 0
    assert Objective.DOOR_BARRICADED in engine.world.objectives
    assert result.emitted[0] == "PLAYER_BARRICADE"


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
    assert result.emitted[0] == "PLAYER_BARRICADE"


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
    assert engine.world.turn == 1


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


# --- talking ----------------------------------------------------------------


def test_talk_without_the_neighbor_is_rejected() -> None:
    engine = make_engine()
    result = engine.submit("talk")
    assert result.kind == "rejected"
    assert result.message == "error: there is no one to talk to"
    assert engine.world.turn == 0
    assert engine.draw_count == 0
    assert engine.world.recruitment == Recruitment()


def test_talk_with_the_neighbor_present_is_rejected() -> None:
    engine = make_engine(world=world_with(neighbor_room=Room.APARTMENT))
    result = engine.submit("talk")
    assert result.kind == "rejected"
    assert result.message == "error: you cannot talk right now"
    assert engine.world.turn == 0
    assert engine.draw_count == 0


# --- surface helpers and forced_surface ------------------------------------


def test_probe_surface_mapping() -> None:
    world = initial_world()
    assert probe_surface("PROBING_DOOR", world) is Surface.DOOR
    assert probe_surface("PROBING_WINDOW", world) is Surface.WINDOW
    assert probe_surface("ASLEEP", world) is None
    assert (
        probe_surface(
            "BREAKING_IN", world_with(forced_surface=Surface.WINDOW)
        )
        is Surface.WINDOW
    )
    with pytest.raises(ValueError):
        probe_surface("BREAKING_IN", world)


def test_surface_state_and_event_mapping() -> None:
    world = initial_world()
    assert surface_state(world, Surface.DOOR) is SurfaceState.OPEN
    assert surface_state(world, Surface.WINDOW) is SurfaceState.SECURED
    assert surface_event(SurfaceState.OPEN) == "SURFACE_OPEN"
    assert surface_event(SurfaceState.SECURED) == "SURFACE_SECURED"
    assert surface_event(SurfaceState.BARRICADED) == "SURFACE_BARRICADED"


def test_breaking_in_without_a_forced_surface_is_an_invariant_error() -> None:
    engine = make_engine(dfa_state="BREAKING_IN")
    with pytest.raises(ValueError):
        engine.submit("wait")
    assert engine.world.turn == 0
    assert engine.dfa_state == "BREAKING_IN"


def test_forced_surface_is_cleared_when_leaving_breaking_in() -> None:
    engine = make_engine(
        world=world_with(forced_surface=Surface.DOOR),
        dfa_state="BREAKING_IN",
    )
    result = engine.submit("use couch on door")
    assert result.kind == "turn"
    assert engine.dfa_state == "GONE"
    assert engine.world.forced_surface is None
    assert engine.world.door is SurfaceState.BARRICADED


@pytest.mark.parametrize(
    "state,forced,label",
    [
        ("ASLEEP", None, "distant"),
        ("STIRRING", None, "distant"),
        ("PROWLING", None, "roaming"),
        ("PROBING_DOOR", None, "at the door"),
        ("PROBING_WINDOW", None, "at the window"),
        ("BREAKING_IN", Surface.DOOR, "at the door"),
        ("BREAKING_IN", Surface.WINDOW, "at the window"),
        ("RETREAT", None, "retreating"),
        ("GONE", None, "gone"),
        ("INSIDE", None, "inside"),
    ],
)
def test_neighbor_observable(
    state: str, forced: Surface | None, label: str
) -> None:
    world = world_with(forced_surface=forced)
    assert neighbor_observable(state, world) == label


def test_neighbor_observable_rejects_deciding() -> None:
    with pytest.raises(ValueError):
        neighbor_observable("DECIDING", initial_world())


# --- immutability and determinism ------------------------------------------


def test_previous_world_snapshot_is_unchanged() -> None:
    engine = make_engine()
    before = engine.world
    result = engine.submit("wait")
    assert result.world is not before
    assert before.turn == 0
    assert before.neighbor_room is None
    assert engine.world.turn == 1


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
