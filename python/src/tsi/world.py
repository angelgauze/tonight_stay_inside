"""Immutable world-state model for Tonight, Stay Inside.

The world owns physical facts: where the player and Neighbor are, the state of
the door and window, what the player carries, how many barricade resources are
available, the remaining countdown, encounter progress, the Neighbor's
conversational disposition, and the game outcome.

It does not own behavior. The Neighbor DFA decides what the Neighbor *does*;
the RNG produces draws; the parser recognizes commands; and the engine applies
command effects. This module has no imports from those modules and no side
effects.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType


class Room(Enum):
    """A physical room in the building."""

    APARTMENT = "apartment"
    LAUNDRY = "laundry"
    ROOF = "roof"
    RECEPTION = "reception"
    JANITOR = "janitor"


class Surface(Enum):
    """A boundary the player can barricade."""

    DOOR = "door"
    WINDOW = "window"


class SurfaceState(Enum):
    """How well a surface resists entry."""

    OPEN = "open"
    SECURED = "secured"
    BARRICADED = "barricaded"


class LadderState(Enum):
    """The roof ladder that reaches the apartment window."""

    INTACT = "intact"
    BROKEN = "broken"


class Item(Enum):
    """A portable object the player can carry."""

    COUCH = "couch"
    PANELS = "panels"
    MOP = "mop"
    KNIFE = "knife"
    DUCT_TAPE = "duct-tape"
    SCREWDRIVER = "screwdriver"
    SPEAR = "spear"


class Disposition(Enum):
    """The Neighbor's conversational state in the dialogue DFA.

    The values match the states declared in ``data/dialogue.fsm``. The dialogue
    machine is separate from the Neighbor controller DFA; see docs/spec/fsm.md.
    """

    HOSTILE = "HOSTILE"
    GUARDED = "GUARDED"
    LISTENING = "LISTENING"
    RECEPTIVE = "RECEPTIVE"
    TRUSTING = "TRUSTING"
    RECRUITED = "RECRUITED"


class Objective(Enum):
    """The security tasks. Each completed task is worth one point."""

    DOOR_BARRICADED = "door_barricaded"
    WINDOW_BARRICADED = "window_barricaded"
    FIRE_ESCAPE_BROKEN = "fire_escape_broken"
    SPEAR_BUILT = "spear_built"
    NEIGHBOR_RECRUITED = "neighbor_recruited"


class Outcome(Enum):
    """The game's current status."""

    PLAYING = "playing"
    VICTORY = "victory"
    DEFEAT = "defeat"


# Fixed item placement. Values are frozensets and the mapping is read-only, so
# the table cannot drift at runtime.
ROOM_ITEMS: Mapping[Room, frozenset[Item]] = MappingProxyType(
    {
        Room.APARTMENT: frozenset({Item.COUCH}),
        Room.LAUNDRY: frozenset({Item.PANELS}),
        Room.ROOF: frozenset({Item.SCREWDRIVER}),
        Room.RECEPTION: frozenset({Item.MOP}),
        Room.JANITOR: frozenset({Item.KNIFE, Item.DUCT_TAPE}),
    }
)

# Fixed room connectivity. Symmetric, no self-loops, every room reachable.
ROOM_EXITS: Mapping[Room, tuple[Room, ...]] = MappingProxyType(
    {
        Room.APARTMENT: (Room.LAUNDRY, Room.JANITOR),
        Room.LAUNDRY: (Room.APARTMENT, Room.ROOF, Room.RECEPTION),
        Room.ROOF: (Room.LAUNDRY, Room.JANITOR),
        Room.RECEPTION: (Room.LAUNDRY, Room.JANITOR),
        Room.JANITOR: (Room.APARTMENT, Room.ROOF, Room.RECEPTION),
    }
)

# Canonical order for Neighbor room selection. The engine filters this tuple by
# adjacency, so the order never depends on set or mapping iteration.
COMMON_ROOMS: tuple[Room, ...] = (
    Room.LAUNDRY,
    Room.ROOF,
    Room.RECEPTION,
    Room.JANITOR,
)

TALKS_TO_RECRUIT = 5

# Successful-talk rank for each dialogue disposition. ``Recruitment.talks`` is
# derived from this table so the DFA state stays authoritative.
DISPOSITION_TALKS: Mapping[Disposition, int] = MappingProxyType(
    {
        Disposition.HOSTILE: 0,
        Disposition.GUARDED: 1,
        Disposition.LISTENING: 2,
        Disposition.RECEPTIVE: 3,
        Disposition.TRUSTING: 4,
        Disposition.RECRUITED: TALKS_TO_RECRUIT,
    }
)

# --- Phase 5 time and check constants --------------------------------------

# The player has 90 minutes until the ending check. One minute is one unit.
START_MINUTES = 90
# Every accepted exploration action costs three minutes.
EXPLORATION_MINUTES = 3
# A normal encounter round costs one minute.
ENCOUNTER_MINUTES = 1
# The player needs at least this many completed objectives to survive.
VICTORY_RATING = 3
# A d20 result of at least this value wins an engagement.
ENGAGE_TARGET = 10
# The highest carried item bonus applies; bonuses never stack.
ITEM_BONUS: Mapping[Item, int] = MappingProxyType(
    {Item.MOP: 2, Item.SPEAR: 5, Item.KNIFE: 3}
)

# The spear recipe. Crafting consumes every ingredient and creates the spear.
SPEAR_RECIPE: frozenset[Item] = frozenset(
    {Item.MOP, Item.KNIFE, Item.DUCT_TAPE}
)


@dataclass(frozen=True)
class Recruitment:
    """Progress toward talking the Neighbor down.

    ``engagement_won`` records the won encounter. ``disposition`` is the
    current state of the separate dialogue DFA (``data/dialogue.fsm``), and
    ``talks`` is derived from it. Keeping the DFA state authoritative avoids a
    hidden counter that could drift from the automaton.
    """

    engagement_won: bool = False
    disposition: Disposition = Disposition.HOSTILE

    def __post_init__(self) -> None:
        if not isinstance(self.disposition, Disposition):
            raise TypeError("disposition must be a Disposition")

    @property
    def talks(self) -> int:
        """Successful-talk rank implied by the current disposition."""

        return DISPOSITION_TALKS[self.disposition]

    @property
    def recruited(self) -> bool:
        return (
            self.engagement_won
            and self.disposition is Disposition.RECRUITED
        )


class EncounterPhase(Enum):
    """How the active encounter is being resolved."""

    HOSTILE = "hostile"
    SUBDUED = "subdued"


@dataclass(frozen=True)
class Encounter:
    """An active occupied-room encounter.

    ``room`` is the common room the player just entered and ``origin`` is the
    room they came from. The origin is used when the player loses the
    engagement and is pushed back. Encounter rooms are never the apartment.

    ``phase`` starts ``HOSTILE``. A won engagement moves it to ``SUBDUED``;
    the Neighbor stays in the room so the player can talk them down.
    """

    room: Room
    origin: Room
    phase: EncounterPhase = EncounterPhase.HOSTILE

    def __post_init__(self) -> None:
        if self.room is Room.APARTMENT:
            raise ValueError("encounters happen in common rooms")
        if self.room is self.origin:
            raise ValueError("an encounter needs a different origin room")
        if self.room not in ROOM_EXITS[self.origin]:
            raise ValueError("the encounter room must be adjacent to the origin")


@dataclass(frozen=True)
class World:
    """A complete snapshot of the game's physical state.

    ``neighbor_room`` is ``None`` while the Neighbor is outside the building.
    ``encounter`` is non-``None`` only while the player is resolving an
    occupied-room encounter. Use ``dataclasses.replace`` to derive the next
    snapshot; do not mutate.
    """

    player_room: Room
    neighbor_room: Room | None
    door: SurfaceState
    window: SurfaceState
    ladder: LadderState
    inventory: frozenset[Item]
    room_items: Mapping[Room, frozenset[Item]]
    barricade_resources: int
    minutes_remaining: int
    recruitment: Recruitment
    outcome: Outcome
    encounter: Encounter | None = None

    def __post_init__(self) -> None:
        if not 0 <= self.minutes_remaining <= START_MINUTES:
            raise ValueError(
                f"minutes_remaining must be between 0 and {START_MINUTES}"
            )
        if self.barricade_resources < 0:
            raise ValueError("barricade_resources must be non-negative")
        if not isinstance(self.inventory, frozenset):
            raise TypeError("inventory must be a frozenset")
        if not isinstance(self.room_items, Mapping):
            raise TypeError("room_items must be a mapping")
        if set(self.room_items) != set(Room):
            raise ValueError("room_items must declare exactly every room")

        frozen_items = {
            room: frozenset(items) for room, items in self.room_items.items()
        }
        object.__setattr__(
            self, "room_items", MappingProxyType(frozen_items)
        )

        placed: set[Item] = set()
        for items in frozen_items.values():
            if placed & items:
                raise ValueError("an item cannot be in more than one room")
            placed |= items
        if placed & self.inventory:
            raise ValueError("an item cannot be both carried and in a room")

        if self.encounter is not None:
            if self.player_room is not self.encounter.room:
                raise ValueError("the player must be in the encounter room")
            if self.neighbor_room is not self.encounter.room:
                raise ValueError("the neighbor must be in the encounter room")
            if (
                self.encounter.phase is EncounterPhase.SUBDUED
                and not self.recruitment.engagement_won
            ):
                raise ValueError(
                    "a subdued encounter requires a won engagement"
                )

        if (
            self.recruitment.recruited
            and self.neighbor_room is not Room.APARTMENT
        ):
            raise ValueError(
                "a recruited neighbor must be in the apartment"
            )

    @property
    def objectives(self) -> frozenset[Objective]:
        """Completed security tasks, derived from the world facts.

        Deriving rather than storing keeps the surface, ladder, inventory, and
        recruitment facts as the single source of truth.
        """

        completed: set[Objective] = set()
        if self.door is SurfaceState.BARRICADED:
            completed.add(Objective.DOOR_BARRICADED)
        if self.window is SurfaceState.BARRICADED:
            completed.add(Objective.WINDOW_BARRICADED)
        if self.ladder is LadderState.BROKEN:
            completed.add(Objective.FIRE_ESCAPE_BROKEN)
        if Item.SPEAR in self.inventory:
            completed.add(Objective.SPEAR_BUILT)
        if self.recruitment.recruited:
            completed.add(Objective.NEIGHBOR_RECRUITED)
        return frozenset(completed)

    @property
    def security_rating(self) -> int:
        """Number of completed objectives; each task is worth one point."""

        return len(self.objectives)


def initial_world() -> World:
    """Return the normative starting state."""

    return World(
        player_room=Room.APARTMENT,
        neighbor_room=None,
        door=SurfaceState.OPEN,
        window=SurfaceState.SECURED,
        ladder=LadderState.INTACT,
        inventory=frozenset(),
        room_items=ROOM_ITEMS,
        barricade_resources=1,
        minutes_remaining=START_MINUTES,
        recruitment=Recruitment(),
        outcome=Outcome.PLAYING,
        encounter=None,
    )
