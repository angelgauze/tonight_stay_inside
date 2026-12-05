"""Tests for the console renderer.

The renderer is presentation-only: these tests pin the visible frame, the map
markers, the status block, and the effect prose without touching the engine.
"""

from __future__ import annotations

import re
from dataclasses import replace

import pytest

from tsi.engine import Effect
from tsi.render import (
    Renderer,
    flee_targets,
    map_lines,
    neighbor_label,
    retrieval_hints,
    status_lines,
)
from tsi.style import COLOR, PLAIN, Styler
from tsi.world import (
    Disposition,
    Encounter,
    EncounterPhase,
    Item,
    LadderState,
    Outcome,
    Recruitment,
    Room,
    SurfaceState,
    World,
    initial_world,
)

ANSI = re.compile(r"\x1b\[[0-9;]*m")


def carried(*items: Item, **changes: object) -> World:
    """Return a world where *items* have been moved into the inventory."""

    base = replace(initial_world(), **changes)
    room_items = dict(base.room_items)
    for item in items:
        for room, contents in room_items.items():
            if item in contents:
                room_items[room] = contents - {item}
    return replace(base, room_items=room_items, inventory=frozenset(items))


def barricaded_world(*, door: bool = False, window: bool = False) -> World:
    """Return an apartment world with the requested surfaces barricaded."""

    room_items = dict(initial_world().room_items)
    if door:
        room_items[Room.APARTMENT] = room_items[Room.APARTMENT] - {Item.COUCH}
    if window:
        room_items[Room.LAUNDRY] = room_items[Room.LAUNDRY] - {Item.PANELS}
    return replace(
        initial_world(),
        room_items=room_items,
        door=SurfaceState.BARRICADED if door else SurfaceState.OPEN,
        window=SurfaceState.BARRICADED if window else SurfaceState.SECURED,
        barricade_resources=0,
    )


def render(
    world: World,
    dfa_state: str = "ASLEEP",
    seed: int = 42,
    effect: Effect | None = None,
    styler: Styler = PLAIN,
) -> list[str]:
    out: list[str] = []
    Renderer(out.append, styler).frame(world, dfa_state, seed, effect)
    return [line[:-1] for line in out]


def test_frame_starts_with_the_fixed_header_and_room_summary() -> None:
    lines = render(initial_world())
    assert lines[0] == "== TONIGHT, STAY INSIDE =="
    assert lines[1] == "seed 000000000000002a   time 0090"
    assert lines[2] == ""
    assert lines[3] == "You are in the Apartment."
    assert lines[4] == "Exits: Laundry, Janitor"
    assert lines[5] == "You see: couch"


def test_frame_shows_installed_items_with_their_surface() -> None:
    lines = render(barricaded_world(door=True, window=True))
    assert "You see: couch (on door), barricade (on window)" in lines


def test_frame_hint_names_a_single_installed_item() -> None:
    assert "Hint: take couch to take it back from the door." in render(
        barricaded_world(door=True)
    )
    assert "Hint: take barricade to take it back from the window." in render(
        barricaded_world(window=True)
    )


def test_frame_hint_for_both_installed_items() -> None:
    lines = render(barricaded_world(door=True, window=True))
    assert "Hint: take couch or take barricade to take them back." in lines


def test_retrieval_hints_are_empty_without_installed_items() -> None:
    assert retrieval_hints(initial_world()) == ()


def test_look_shows_installed_items_and_hint() -> None:
    out: list[str] = []
    Renderer(out.append).info(
        "look", barricaded_world(door=True, window=True), "ASLEEP"
    )
    assert "You see: couch (on door), barricade (on window)\n" in out
    assert "Hint: take couch or take barricade to take them back.\n" in out


def test_frame_draws_the_boxed_map_and_marks_the_player() -> None:
    lines = render(initial_world())
    assert any("Apartment @" in line for line in lines)
    assert any("Laundry" in line for line in lines)
    assert any("Roof" in line for line in lines)
    assert any("Reception" in line for line in lines)
    assert any("Janitor" in line for line in lines)
    assert "@ you    0^0 neighbor" in lines


def test_frame_ends_with_the_status_block() -> None:
    lines = render(initial_world())
    assert lines[-7:] == [
        "you       apartment",
        "door      open",
        "window    secured",
        "barricades 1",
        "neighbor  distant",
        "security  0/5",
        "objectives [ ] door  [ ] window  [ ] ladder  [ ] spear  [ ] neighbor",
    ]


def test_neighbor_marker_is_visible_only_while_prowling() -> None:
    world = replace(
        initial_world(), player_room=Room.LAUNDRY, neighbor_room=Room.JANITOR
    )
    visible = map_lines(world, "PROWLING", PLAIN)
    hidden = map_lines(world, "ASLEEP", PLAIN)

    assert any("Laundry @" in line for line in visible)
    assert any("Closet 0^0" in line for line in visible)
    assert not any("0^0" in line for line in hidden[:-1])
    assert hidden[-1] == "@ you    0^0 neighbor"


def test_recruited_neighbor_is_marked_in_the_apartment() -> None:
    world = replace(
        initial_world(),
        neighbor_room=Room.APARTMENT,
        recruitment=Recruitment(
            engagement_won=True, disposition=Disposition.RECRUITED
        ),
    )

    lines = map_lines(world, "ASLEEP", PLAIN)
    status = status_lines(world, "ASLEEP", PLAIN)

    assert any("Apartment @ 0^0" in line for line in lines)
    assert status[4] == "neighbor  recruited"


@pytest.mark.parametrize(
    ("state", "label"),
    [
        ("ASLEEP", "distant"),
        ("STIRRING", "distant"),
        ("PROWLING", "roaming"),
        ("RETREAT", "retreating"),
        ("GONE", "gone"),
    ],
)
def test_neighbor_label_maps_the_hidden_dfa_to_an_observable(
    state: str, label: str
) -> None:
    assert neighbor_label(state) == label


def test_status_shows_security_and_objective_progress() -> None:
    world = carried(
        Item.SPEAR,
        door=SurfaceState.BARRICADED,
        ladder=LadderState.BROKEN,
    )
    lines = status_lines(world, "PROWLING", PLAIN)
    assert lines[4] == "neighbor  roaming"
    assert lines[5] == "security  3/5"
    assert lines[6] == (
        "objectives [x] door  [ ] window  [x] ladder  [x] spear  [ ] neighbor"
    )


def test_inventory_is_empty_or_sorted() -> None:
    empty: list[str] = []
    Renderer(empty.append).info("inventory", initial_world(), "ASLEEP")
    assert empty == ["You are carrying nothing.\n"]

    carried_out: list[str] = []
    world = carried(Item.SPEAR, Item.MOP, Item.KNIFE)
    Renderer(carried_out.append).info("inventory", world, "ASLEEP")
    assert carried_out == [
        "You are carrying:\n",
        "  - mop\n",
        "  - knife\n",
        "  - spear\n",
    ]


@pytest.mark.parametrize(
    ("effect", "expected"),
    [
        (Effect("moved", "laundry"), "You move to the Laundry."),
        (Effect("took", "mop"), "You take the mop."),
        (
            Effect("took_back", "couch"),
            "You take the couch back from the door.",
        ),
        (
            Effect("took_back", "panels"),
            "You take the barricade back from the window.",
        ),
        (Effect("used_couch"), "You barricade the door with the couch."),
        (Effect("used_panels"), "You barricade the window with the panels."),
        (
            Effect("used_screwdriver"),
            "You unscrew the ladder. The fire escape is broken.",
        ),
        (Effect("crafted_spear"), "You build a spear."),
        (Effect("waited"), "You wait."),
        (
            Effect("encounter_started", "laundry"),
            "You enter the Laundry. The neighbor is here!",
        ),
        (
            Effect("engage_won"),
            "You overpower the neighbor. They are subdued.",
        ),
        (
            Effect("engage_lost", "apartment"),
            "The neighbor drives you back to the Apartment.",
        ),
        (
            Effect("talk_advanced", "GUARDED"),
            "The neighbor is now guarded.",
        ),
        (
            Effect("talk_stalled", "HOSTILE"),
            "The neighbor remains hostile.",
        ),
        (
            Effect("talk_regressed", "HOSTILE"),
            "The neighbor is now hostile.",
        ),
        (Effect("recruited"), "The neighbor agrees to help you."),
        (Effect("fled", "roof"), "You flee to the Roof."),
    ],
)
def test_effect_text_covers_every_engine_effect(
    effect: Effect, expected: str
) -> None:
    assert Renderer(lambda _: None).effect_text(effect) == expected


def test_encounter_panel_lists_actions_exits_and_bonus() -> None:
    world = carried(
        Item.MOP,
        player_room=Room.LAUNDRY,
        neighbor_room=Room.LAUNDRY,
        encounter=Encounter(Room.LAUNDRY, Room.APARTMENT),
    )
    lines = render(world, "PROWLING")
    assert "ENCOUNTER" in lines
    assert "The neighbor is here." in lines
    assert "Options: engage | flee <room>" in lines
    assert "Exits: Apartment, Roof, Reception" in lines
    assert "Item bonus: mop +2 (target 10)" in lines


def test_subdued_encounter_panel_shows_disposition_and_talk_options() -> None:
    world = replace(
        initial_world(),
        player_room=Room.LAUNDRY,
        neighbor_room=Room.LAUNDRY,
        recruitment=Recruitment(
            engagement_won=True, disposition=Disposition.GUARDED
        ),
        encounter=Encounter(
            Room.LAUNDRY,
            Room.APARTMENT,
            phase=EncounterPhase.SUBDUED,
        ),
    )
    lines = render(world, "PROWLING")
    assert "NEIGHBOR" in lines
    assert "The neighbor is subdued but wary." in lines
    assert "Disposition: guarded" in lines
    assert "Progress: 1/5" in lines
    assert (
        "Options: talk calm | talk apologize | talk reason | "
        "talk threaten | flee <room>"
    ) in lines
    assert "Exits: Apartment, Roof, Reception" in lines


def test_flee_targets_respect_a_barricaded_door() -> None:
    world = replace(
        initial_world(),
        door=SurfaceState.BARRICADED,
        player_room=Room.LAUNDRY,
        neighbor_room=Room.LAUNDRY,
        encounter=Encounter(Room.LAUNDRY, Room.APARTMENT),
    )
    assert flee_targets(world) == (Room.ROOF, Room.RECEPTION)


def test_victory_ending_is_reported() -> None:
    out: list[str] = []
    world = replace(initial_world(), outcome=Outcome.VICTORY)
    Renderer(out.append).ending(world)
    assert "== SURVIVED ==\n" in out
    assert "The police arrive and eliminate the entity.\n" in out


def test_defeat_ending_is_reported() -> None:
    out: list[str] = []
    world = replace(initial_world(), outcome=Outcome.DEFEAT)
    Renderer(out.append).ending(world)
    assert "== THE ENTITY ARRIVES ==\n" in out
    assert "Your apartment was not secure enough.\n" in out


def test_colour_is_a_presentation_layer_only() -> None:
    world = replace(
        initial_world(), player_room=Room.LAUNDRY, neighbor_room=Room.JANITOR
    )
    plain = render(world, "PROWLING")
    coloured = render(world, "PROWLING", styler=COLOR)

    assert coloured != plain
    assert [ANSI.sub("", line) for line in coloured] == plain
