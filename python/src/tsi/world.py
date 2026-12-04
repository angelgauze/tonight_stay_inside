"""Immutable world-state model for Tonight, Stay Inside.

The world owns physical facts: where the player and Neighbor are, the state of
the door and window, what the player carries, how many barricade resources are
available, the turn number, encounter progress, and the game outcome.

It does not own behavior. The Neighbor DFA decides what the Neighbor *does*;
the RNG produces draws; the parser recognizes commands; and a future engine
applies command effects. This module has no imports from those modules and no
side effects.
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
    """A boundary the Neighbor can probe."""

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


class Objective(Enum):
    """The five security tasks. Each completed task is worth one point."""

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


@dataclass(frozen=True)
class Recruitment:
    """Progress toward talking the Neighbor down.

    ``recruited`` requires both a won engagement and five successful talks.
    Whether a talk is legal right now is the future engine's concern.
    """

    engagement_won: bool = False
    talks: int = 0

    def __post_init__(self) -> None:
        if not 0 <= self.talks <= TALKS_TO_RECRUIT:
            raise ValueError(
                f"talks must be between 0 and {TALKS_TO_RECRUIT}"
            )

    @property
    def recruited(self) -> bool:
        return self.engagement_won and self.talks >= TALKS_TO_RECRUIT


@dataclass(frozen=True)
class World:
    """A complete snapshot of the game's physical state.

    ``neighbor_room`` is ``None`` while the Neighbor is outside the building.
    Use ``dataclasses.replace`` to derive the next snapshot; do not mutate.
    """

    player_room: Room
    neighbor_room: Room | None
    door: SurfaceState
    window: SurfaceState
    ladder: LadderState
    inventory: frozenset[Item]
    room_items: Mapping[Room, frozenset[Item]]
    barricade_resources: int
    turn: int
    recruitment: Recruitment
    outcome: Outcome
    forced_surface: Surface | None = None

    def __post_init__(self) -> None:
        if self.turn < 0:
            raise ValueError("turn must be non-negative")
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
    """Return the normative Slice 1 starting state."""

    return World(
        player_room=Room.APARTMENT,
        neighbor_room=None,
        door=SurfaceState.OPEN,
        window=SurfaceState.SECURED,
        ladder=LadderState.INTACT,
        inventory=frozenset(),
        room_items=ROOM_ITEMS,
        barricade_resources=1,
        turn=0,
        recruitment=Recruitment(),
        outcome=Outcome.PLAYING,
        forced_surface=None,
    )
