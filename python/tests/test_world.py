"""Tests for the immutable world-state model.

These tests assert the initial state, the derived objective view, the Phase 5
time and encounter fields, and the validation that keeps impossible states out.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace

import pytest

from tsi.commands import load_default
from tsi.world import (
    COMMON_ROOMS,
    ROOM_EXITS,
    ROOM_ITEMS,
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
    Surface,
    SurfaceState,
    World,
    initial_world,
)


def test_room_items_mapping_is_complete_and_immutable() -> None:
    assert dict(ROOM_ITEMS) == {
        Room.APARTMENT: frozenset({Item.COUCH}),
        Room.LAUNDRY: frozenset({Item.PANELS}),
        Room.ROOF: frozenset({Item.SCREWDRIVER}),
        Room.RECEPTION: frozenset({Item.KNIFE, Item.DUCT_TAPE}),
        Room.JANITOR: frozenset({Item.MOP}),
    }
    assert all(isinstance(items, frozenset) for items in ROOM_ITEMS.values())
    with pytest.raises(TypeError):
        ROOM_ITEMS[Room.APARTMENT] = frozenset()  # type: ignore[index]


def test_initial_world_matches_the_starting_state() -> None:
    world = initial_world()
    assert world.player_room is Room.APARTMENT
    assert world.neighbor_room is None
    assert world.door is SurfaceState.OPEN
    assert world.window is SurfaceState.SECURED
    assert world.ladder is LadderState.INTACT
    assert world.inventory == frozenset()
    assert isinstance(world.inventory, frozenset)
    assert dict(world.room_items) == dict(ROOM_ITEMS)
    assert all(
        isinstance(items, frozenset) for items in world.room_items.values()
    )
    assert world.barricade_resources == 1
    assert world.minutes_remaining == START_MINUTES
    assert world.recruitment == Recruitment()
    assert world.outcome is Outcome.PLAYING
    assert world.encounter is None


def test_initial_room_items_match_approved_configuration() -> None:
    assert dict(initial_world().room_items) == dict(ROOM_ITEMS)


def test_world_room_items_are_immutable() -> None:
    world = initial_world()
    with pytest.raises(TypeError):
        world.room_items[Room.APARTMENT] = frozenset()  # type: ignore[index]
    with pytest.raises(AttributeError):
        world.room_items[Room.APARTMENT].add(Item.MOP)


def test_room_items_are_copied_from_mutable_input() -> None:
    source = {room: frozenset(items) for room, items in ROOM_ITEMS.items()}
    world = replace(initial_world(), room_items=source)
    source[Room.APARTMENT] = frozenset()
    assert world.room_items[Room.APARTMENT] == frozenset({Item.COUCH})


def test_item_can_move_from_a_room_to_inventory() -> None:
    before = initial_world()
    room_items = dict(before.room_items)
    room_items[Room.RECEPTION] = room_items[Room.RECEPTION] - {Item.KNIFE}
    after = replace(
        before,
        room_items=room_items,
        inventory=before.inventory | {Item.KNIFE},
    )
    assert Item.KNIFE not in after.room_items[Room.RECEPTION]
    assert Item.KNIFE in after.inventory


def test_original_world_is_unchanged_after_moving_an_item() -> None:
    before = initial_world()
    room_items = dict(before.room_items)
    room_items[Room.RECEPTION] = room_items[Room.RECEPTION] - {Item.KNIFE}
    after = replace(
        before,
        room_items=room_items,
        inventory=before.inventory | {Item.KNIFE},
    )
    assert Item.KNIFE in before.room_items[Room.RECEPTION]
    assert Item.KNIFE not in before.inventory
    assert before != after


def test_world_rejects_an_item_both_carried_and_in_a_room() -> None:
    with pytest.raises(ValueError):
        replace(initial_world(), inventory=frozenset({Item.COUCH}))


def test_world_rejects_an_item_in_two_rooms() -> None:
    room_items = dict(initial_world().room_items)
    room_items[Room.RECEPTION] = room_items[Room.RECEPTION] | {Item.COUCH}
    with pytest.raises(ValueError):
        replace(initial_world(), room_items=room_items)


def test_world_room_items_must_cover_every_room() -> None:
    room_items = dict(initial_world().room_items)
    del room_items[Room.ROOF]
    with pytest.raises(ValueError):
        replace(initial_world(), room_items=room_items)


def test_world_rejects_non_mapping_room_items() -> None:
    with pytest.raises(TypeError):
        replace(initial_world(), room_items=[])  # type: ignore[arg-type]


def test_initial_world_has_no_objectives() -> None:
    world = initial_world()
    assert world.objectives == frozenset()
    assert isinstance(world.objectives, frozenset)
    assert world.security_rating == 0


def test_initial_world_is_deterministic() -> None:
    assert initial_world() == initial_world()


def test_enum_values_match_command_vocabulary() -> None:
    grammar = load_default()
    assert {room.value for room in Room} == grammar.vocab["room"]
    assert {item.value for item in Item} == grammar.vocab["item"]
    assert {surface.value for surface in Surface} == grammar.vocab["surface"]
    assert {surface.value for surface in Surface} | {"ladder"} == (
        grammar.vocab["target"]
    )


def test_outcome_values() -> None:
    assert {outcome.value for outcome in Outcome} == {
        "playing",
        "victory",
        "defeat",
    }


@pytest.mark.parametrize(
    "engagement_won,disposition,recruited",
    [
        (False, Disposition.HOSTILE, False),
        (False, Disposition.RECRUITED, False),
        (True, Disposition.HOSTILE, False),
        (True, Disposition.TRUSTING, False),
        (True, Disposition.RECRUITED, True),
    ],
)
def test_recruitment_truth_table(
    engagement_won: bool, disposition: Disposition, recruited: bool
) -> None:
    progress = Recruitment(
        engagement_won=engagement_won, disposition=disposition
    )
    assert progress.recruited is recruited


@pytest.mark.parametrize(
    "disposition,talks",
    [
        (Disposition.HOSTILE, 0),
        (Disposition.GUARDED, 1),
        (Disposition.LISTENING, 2),
        (Disposition.RECEPTIVE, 3),
        (Disposition.TRUSTING, 4),
        (Disposition.RECRUITED, 5),
    ],
)
def test_recruitment_talks_are_derived_from_disposition(
    disposition: Disposition, talks: int
) -> None:
    assert Recruitment(disposition=disposition).talks == talks


def test_recruitment_rejects_a_non_disposition() -> None:
    with pytest.raises(TypeError):
        Recruitment(disposition="HOSTILE")  # type: ignore[arg-type]


def test_recruited_neighbor_must_be_in_the_apartment() -> None:
    recruited = Recruitment(
        engagement_won=True, disposition=Disposition.RECRUITED
    )
    for neighbor_room in (None, Room.LAUNDRY):
        with pytest.raises(ValueError):
            replace(
                initial_world(),
                recruitment=recruited,
                neighbor_room=neighbor_room,
            )

    world = replace(
        initial_world(),
        recruitment=recruited,
        neighbor_room=Room.APARTMENT,
    )
    assert world.neighbor_room is Room.APARTMENT


@pytest.mark.parametrize(
    "changes,objective",
    [
        ({"door": SurfaceState.BARRICADED}, Objective.DOOR_BARRICADED),
        ({"window": SurfaceState.BARRICADED}, Objective.WINDOW_BARRICADED),
        ({"ladder": LadderState.BROKEN}, Objective.FIRE_ESCAPE_BROKEN),
        ({"inventory": frozenset({Item.SPEAR})}, Objective.SPEAR_BUILT),
        (
            {
                "recruitment": Recruitment(
                    engagement_won=True,
                    disposition=Disposition.RECRUITED,
                ),
                "neighbor_room": Room.APARTMENT,
            },
            Objective.NEIGHBOR_RECRUITED,
        ),
    ],
)
def test_each_objective_is_derived(
    changes: dict[str, object], objective: Objective
) -> None:
    world = replace(initial_world(), **changes)
    assert world.objectives == frozenset({objective})
    assert world.security_rating == 1


def test_all_objectives_score_five() -> None:
    world = replace(
        initial_world(),
        door=SurfaceState.BARRICADED,
        window=SurfaceState.BARRICADED,
        ladder=LadderState.BROKEN,
        inventory=frozenset({Item.SPEAR}),
        recruitment=Recruitment(
            engagement_won=True, disposition=Disposition.RECRUITED
        ),
        neighbor_room=Room.APARTMENT,
    )
    assert world.objectives == frozenset(Objective)
    assert world.security_rating == 5


def test_security_rating_counts_each_task_once() -> None:
    world = replace(
        initial_world(),
        door=SurfaceState.BARRICADED,
        ladder=LadderState.BROKEN,
    )
    assert world.security_rating == 2


@pytest.mark.parametrize("room", [None, *Room])
def test_neighbor_room_accepts_outside_and_every_room(room: Room | None) -> None:
    world = replace(initial_world(), neighbor_room=room)
    assert world.neighbor_room is room


@pytest.mark.parametrize("state", list(SurfaceState))
def test_surfaces_accept_every_state(state: SurfaceState) -> None:
    world = replace(initial_world(), door=state)
    assert world.door is state


def test_barricade_resources_accept_zero_and_two() -> None:
    assert replace(initial_world(), barricade_resources=0).barricade_resources == 0
    assert replace(initial_world(), barricade_resources=2).barricade_resources == 2


@pytest.mark.parametrize("minutes", [-1, -100, START_MINUTES + 1])
def test_world_rejects_out_of_range_minutes(minutes: int) -> None:
    with pytest.raises(ValueError):
        replace(initial_world(), minutes_remaining=minutes)


def test_world_accepts_zero_minutes() -> None:
    assert replace(initial_world(), minutes_remaining=0).minutes_remaining == 0


@pytest.mark.parametrize("resources", [-1, -100])
def test_world_rejects_negative_barricade_resources(resources: int) -> None:
    with pytest.raises(ValueError):
        replace(initial_world(), barricade_resources=resources)


def test_world_rejects_mutable_inventory() -> None:
    with pytest.raises(TypeError):
        replace(initial_world(), inventory={Item.MOP})  # type: ignore[arg-type]


def test_world_is_frozen() -> None:
    world = initial_world()
    with pytest.raises(FrozenInstanceError):
        world.minutes_remaining = 1  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        world.inventory = frozenset()  # type: ignore[misc]


def test_world_type_is_importable() -> None:
    assert isinstance(initial_world(), World)


# --- encounters -------------------------------------------------------------


def test_encounter_accepts_an_adjacent_common_room() -> None:
    encounter = Encounter(room=Room.LAUNDRY, origin=Room.APARTMENT)
    assert encounter.room is Room.LAUNDRY
    assert encounter.origin is Room.APARTMENT
    assert encounter.phase is EncounterPhase.HOSTILE


def test_world_requires_a_won_engagement_for_a_subdued_encounter() -> None:
    with pytest.raises(ValueError):
        replace(
            initial_world(),
            player_room=Room.LAUNDRY,
            neighbor_room=Room.LAUNDRY,
            encounter=Encounter(
                room=Room.LAUNDRY,
                origin=Room.APARTMENT,
                phase=EncounterPhase.SUBDUED,
            ),
        )


def test_world_accepts_a_subdued_encounter_after_a_win() -> None:
    world = replace(
        initial_world(),
        player_room=Room.LAUNDRY,
        neighbor_room=Room.LAUNDRY,
        recruitment=Recruitment(engagement_won=True),
        encounter=Encounter(
            room=Room.LAUNDRY,
            origin=Room.APARTMENT,
            phase=EncounterPhase.SUBDUED,
        ),
    )
    assert world.encounter is not None
    assert world.encounter.phase is EncounterPhase.SUBDUED


def test_encounter_rejects_the_apartment() -> None:
    with pytest.raises(ValueError):
        Encounter(room=Room.APARTMENT, origin=Room.LAUNDRY)


def test_encounter_rejects_the_same_origin() -> None:
    with pytest.raises(ValueError):
        Encounter(room=Room.LAUNDRY, origin=Room.LAUNDRY)


def test_encounter_rejects_a_non_adjacent_origin() -> None:
    with pytest.raises(ValueError):
        Encounter(room=Room.JANITOR, origin=Room.LAUNDRY)


def test_world_requires_the_player_in_the_encounter_room() -> None:
    with pytest.raises(ValueError):
        replace(
            initial_world(),
            player_room=Room.APARTMENT,
            neighbor_room=Room.LAUNDRY,
            encounter=Encounter(room=Room.LAUNDRY, origin=Room.APARTMENT),
        )


def test_world_requires_the_neighbor_in_the_encounter_room() -> None:
    with pytest.raises(ValueError):
        replace(
            initial_world(),
            player_room=Room.LAUNDRY,
            neighbor_room=Room.ROOF,
            encounter=Encounter(room=Room.LAUNDRY, origin=Room.APARTMENT),
        )


def test_world_accepts_a_consistent_encounter() -> None:
    world = replace(
        initial_world(),
        player_room=Room.LAUNDRY,
        neighbor_room=Room.LAUNDRY,
        encounter=Encounter(room=Room.LAUNDRY, origin=Room.APARTMENT),
    )
    assert world.encounter is not None
    assert world.encounter.room is Room.LAUNDRY


# --- room graph -------------------------------------------------------------


def test_room_exits_cover_every_room_without_self_loops() -> None:
    assert set(ROOM_EXITS) == set(Room)
    for room, exits in ROOM_EXITS.items():
        assert room not in exits
        assert all(isinstance(exit_room, Room) for exit_room in exits)
        assert len(set(exits)) == len(exits)


def test_room_exits_are_symmetric() -> None:
    for room, exits in ROOM_EXITS.items():
        for exit_room in exits:
            assert room in ROOM_EXITS[exit_room]


def test_every_room_is_reachable() -> None:
    seen = {Room.APARTMENT}
    frontier = [Room.APARTMENT]
    while frontier:
        room = frontier.pop()
        for exit_room in ROOM_EXITS[room]:
            if exit_room not in seen:
                seen.add(exit_room)
                frontier.append(exit_room)
    assert seen == set(Room)


def test_room_exits_mapping_is_immutable() -> None:
    with pytest.raises(TypeError):
        ROOM_EXITS[Room.APARTMENT] = ()  # type: ignore[index]


def test_common_rooms_are_the_non_apartment_rooms_in_canonical_order() -> None:
    assert COMMON_ROOMS == (
        Room.LAUNDRY,
        Room.ROOF,
        Room.RECEPTION,
        Room.JANITOR,
    )
    assert set(COMMON_ROOMS) == set(Room) - {Room.APARTMENT}


def test_common_room_subgraph_is_connected() -> None:
    seen = {COMMON_ROOMS[0]}
    frontier = [COMMON_ROOMS[0]]
    while frontier:
        room = frontier.pop()
        for exit_room in ROOM_EXITS[room]:
            if exit_room in COMMON_ROOMS and exit_room not in seen:
                seen.add(exit_room)
                frontier.append(exit_room)
    assert seen == set(COMMON_ROOMS)


def test_every_common_room_has_two_common_neighbors() -> None:
    for room in COMMON_ROOMS:
        neighbors = [
            exit_room
            for exit_room in ROOM_EXITS[room]
            if exit_room in COMMON_ROOMS
        ]
        assert len(neighbors) == 2
