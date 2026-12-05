"""Console rendering for exploration, status, encounters, and endings.

The renderer reads ``World`` and ``EngineResult`` values; it never mutates game
state, consumes randomness, or feeds the Neighbor DFA. All strings are built in
a fixed order so scripted output is deterministic.
"""

from __future__ import annotations

from collections.abc import Callable

from tsi.engine import Effect
from tsi.rng import hex16
from tsi.style import PLAIN, Styler
from tsi.world import (
    ITEM_BONUS,
    ROOM_EXITS,
    VICTORY_RATING,
    EncounterPhase,
    Item,
    Objective,
    Outcome,
    Room,
    SurfaceState,
    World,
)

Writer = Callable[[str], None]

ROOM_NAMES: dict[Room, str] = {
    Room.APARTMENT: "Apartment",
    Room.LAUNDRY: "Laundry",
    Room.ROOF: "Roof",
    Room.RECEPTION: "Reception",
    Room.JANITOR: "Janitor",
}

ROOM_DESCRIPTIONS: dict[Room, str] = {
    Room.APARTMENT: "Your apartment. The TV is still on.",
    Room.LAUNDRY: "Rows of washers line the wall.",
    Room.ROOF: "The roof is exposed to the night air.",
    Room.RECEPTION: "The reception desk is abandoned.",
    Room.JANITOR: "Shelves of tools and supplies fill the room.",
}

ITEM_NAMES: dict[Item, str] = {
    Item.COUCH: "couch",
    Item.PANELS: "panels",
    Item.MOP: "mop",
    Item.KNIFE: "knife",
    Item.DUCT_TAPE: "duct tape",
    Item.SCREWDRIVER: "screwdriver",
    Item.SPEAR: "spear",
}

ITEM_ORDER: tuple[Item, ...] = (
    Item.COUCH,
    Item.PANELS,
    Item.MOP,
    Item.KNIFE,
    Item.DUCT_TAPE,
    Item.SCREWDRIVER,
    Item.SPEAR,
)

OBJECTIVE_ORDER: tuple[Objective, ...] = (
    Objective.DOOR_BARRICADED,
    Objective.WINDOW_BARRICADED,
    Objective.FIRE_ESCAPE_BROKEN,
    Objective.SPEAR_BUILT,
    Objective.NEIGHBOR_RECRUITED,
)

OBJECTIVE_NAMES: dict[Objective, str] = {
    Objective.DOOR_BARRICADED: "door",
    Objective.WINDOW_BARRICADED: "window",
    Objective.FIRE_ESCAPE_BROKEN: "ladder",
    Objective.SPEAR_BUILT: "spear",
    Objective.NEIGHBOR_RECRUITED: "neighbor",
}

HELP_LINES: tuple[str, ...] = (
    "Commands:",
    "  help                       show this help",
    "  look                       describe the current room",
    "  go <room>                  move (3 min)",
    "  take <item>                pick up or take back couch/barricade (3 min)",
    "  use <item> on <target>     use an item (3 min)",
    "  craft <craftable>          build an item (3 min)",
    "  inventory                  list carried items",
    "  status                     show status and objectives",
    "  wait                       pass 3 minutes",
    "  talk <approach>            talk the neighbor down (after subduing, 1 min)",
    "                             approach: calm, apologize, reason, threaten",
    "  engage                     fight the neighbor (encounter only, 1 min)",
    "  flee <room>                escape (encounter only, 2-3 min)",
    "  quit                       leave the game",
)


def neighbor_label(dfa_state: str) -> str:
    """Player-visible Neighbor state, mirroring the engine's mapping."""

    if dfa_state in ("ASLEEP", "STIRRING"):
        return "distant"
    if dfa_state == "PROWLING":
        return "roaming"
    if dfa_state == "RETREAT":
        return "retreating"
    if dfa_state == "GONE":
        return "gone"
    return "distant"


def _visible_neighbor(world: World, dfa_state: str) -> Room | None:
    if world.recruitment.recruited:
        return Room.APARTMENT
    if dfa_state != "PROWLING":
        return None
    return world.neighbor_room


def _installed_items(world: World) -> tuple[tuple[Item, str], ...]:
    """Recoverable items placed on apartment surfaces, in item order."""

    if world.player_room is not Room.APARTMENT:
        return ()
    installed: list[tuple[Item, str]] = []
    if world.door is SurfaceState.BARRICADED:
        installed.append((Item.COUCH, "door"))
    if world.window is SurfaceState.BARRICADED:
        installed.append((Item.PANELS, "window"))
    return tuple(installed)


def _visible_items(world: World) -> tuple[tuple[Item, str | None], ...]:
    """Room items plus recoverable items installed on apartment surfaces."""

    installed = {item: surface for item, surface in _installed_items(world)}
    visible: list[tuple[Item, str | None]] = []
    for item in ITEM_ORDER:
        if item in world.room_items[world.player_room]:
            visible.append((item, None))
        elif item in installed:
            visible.append((item, installed[item]))
    return tuple(visible)


def _display_name(item: Item, surface: str | None) -> str:
    """The player-facing name, using the installed form when appropriate."""

    if item is Item.PANELS and surface == "window":
        return "barricade"
    return ITEM_NAMES[item]


def _item_list(world: World, styler: Styler) -> str:
    names: list[str] = []
    for item, surface in _visible_items(world):
        name = _display_name(item, surface)
        if surface is not None:
            name = f"{name} (on {surface})"
        names.append(styler.paint("item", name))
    return ", ".join(names)


def retrieval_hints(world: World) -> tuple[str, ...]:
    """A short hint for taking installed items back from their surface."""

    installed = _installed_items(world)
    if not installed:
        return ()
    if len(installed) == 2:
        return ("Hint: take couch or take barricade to take them back.",)
    item, surface = installed[0]
    name = _display_name(item, surface)
    return (f"Hint: take {name} to take it back from the {surface}.",)


def _room_markers(room: Room, world: World, dfa_state: str) -> str:
    """The marker suffix for a room label, in player-then-Neighbor order."""

    markers = ""
    if room is world.player_room:
        markers += " @"
    if room is _visible_neighbor(world, dfa_state):
        markers += " 0^0"
    return markers


def _cell(text: str, width: int, styler: Styler) -> str:
    padded = f"{text:^{width}}"
    padded = padded.replace("@", styler.paint("player", "@"))
    padded = padded.replace("0^0", styler.paint("neighbor", "0^0"))
    return styler.paint("heading", padded)


def _left_cell(text: str, width: int, styler: Styler) -> str:
    padded = f"{text:<{width}}"
    padded = padded.replace("@", styler.paint("player", "@"))
    padded = padded.replace("0^0", styler.paint("neighbor", "0^0"))
    return styler.paint("heading", padded)


def map_lines(world: World, dfa_state: str, styler: Styler) -> tuple[str, ...]:
    """Render the building floor plan with the player and Neighbor markers."""

    laundry = _cell(
        "Laundry" + _room_markers(Room.LAUNDRY, world, dfa_state),
        22,
        styler,
    )
    apartment = _cell(
        "Your Apartment" + _room_markers(Room.APARTMENT, world, dfa_state),
        20,
        styler,
    )
    roof_text = " Roof" + _room_markers(Room.ROOF, world, dfa_state)
    roof = _left_cell(roof_text, 7, styler)
    reception = _cell(
        "Reception" + _room_markers(Room.RECEPTION, world, dfa_state),
        15,
        styler,
    )
    janitor_top = _cell("Janitor's", 16, styler)
    janitor_bottom = _cell(
        "Closet" + _room_markers(Room.JANITOR, world, dfa_state),
        16,
        styler,
    )

    def muted(text: str) -> str:
        return styler.paint("muted", text)
    top_machine = (
        "|"
        + "[O][O][O][O][O][O][O] "
        + "|"
        + " " * 16
        + "|"
        + " " * 20
        + "|"
        + " " * 5
        + "|"
    )
    top_blank = (
        "|" + " " * 22 + "|" + " " * 16 + "|" + " " * 20 + "|" + " " * 5 + "|"
    )
    top_label = (
        muted("|")
        + laundry
        + muted("|" + " " * 16 + "|")
        + apartment
        + muted("|" + " " * 5 + "|")
    )
    roof_prefix = " ___________\\  _ "
    roof_suffix = "_  \\" + "_" * 33 + "      |"
    bottom_label = (
        muted("|")
        + reception
        + muted("|______|")
        + janitor_top
        + muted("|" + " " * 20 + "|" + " " * 5 + "|")
    )
    bottom_janitor = (
        muted("|__]    ______  |______|")
        + janitor_bottom
        + muted("|" + " " * 20 + "|" + " " * 5 + "|")
    )
    bottom_art = (
        "|__]   /        |______|" + " " * 16 + "|" + " " * 20 + "|" + " " * 5 + "|"
    )
    bottom_blank = (
        "|__]            |______|" + " " * 16 + "|" + " " * 20 + "|" + " " * 5 + "|"
    )
    bottom_border = (
        "|__]____________|______|"
        + "_" * 16
        + "|"
        + "_" * 20
        + "|"
        + "_" * 5
        + "|"
    )

    return (
        muted(" " * 54 + " ______"),
        muted("_" * 54 + "/_|||||_______"),
        muted(top_machine),
        muted(top_blank),
        top_label,
        muted(top_blank),
        muted(
            "|___\\_/____\\ __________|________________|"
            "________\\  _________|     |"
        ),
        muted(" " * 67 + "|"),
        muted(roof_prefix) + roof + muted(roof_suffix),
        bottom_label,
        bottom_janitor,
        muted(bottom_art),
        muted(bottom_blank),
        muted(bottom_border),
        muted("@ you    0^0 neighbor"),
    )


def _status_line(label: str, value: str, styler: Styler) -> str:
    padding = " " if len(label) >= 10 else " " * (10 - len(label))
    return styler.paint("muted", label + padding) + value


def status_lines(
    world: World, dfa_state: str, styler: Styler
) -> tuple[str, ...]:
    """The fixed status block plus security and objective progress."""

    door_role = (
        "success"
        if world.door is SurfaceState.BARRICADED
        else "warning"
        if world.door is SurfaceState.OPEN
        else "muted"
    )
    window_role = (
        "success"
        if world.window is SurfaceState.BARRICADED
        else "warning"
        if world.window is SurfaceState.OPEN
        else "muted"
    )
    neighbor = (
        "recruited"
        if world.recruitment.recruited
        else neighbor_label(dfa_state)
    )
    neighbor_role = {
        "roaming": "danger",
        "retreating": "warning",
        "distant": "muted",
        "gone": "muted",
        "recruited": "success",
    }[neighbor]
    security_role = (
        "success"
        if world.security_rating >= VICTORY_RATING
        else "warning"
    )
    barricade_role = "warning" if world.barricade_resources == 0 else "muted"

    completed = world.objectives
    objective_text = "  ".join(
        styler.paint(
            "success" if objective in completed else "muted",
            f"[{'x' if objective in completed else ' '}] "
            f"{OBJECTIVE_NAMES[objective]}",
        )
        for objective in OBJECTIVE_ORDER
    )

    return (
        _status_line(
            "you",
            styler.paint("room", world.player_room.value),
            styler,
        ),
        _status_line(
            "door",
            styler.paint(door_role, world.door.value),
            styler,
        ),
        _status_line(
            "window",
            styler.paint(window_role, world.window.value),
            styler,
        ),
        _status_line(
            "barricades",
            styler.paint(
                barricade_role, str(world.barricade_resources)
            ),
            styler,
        ),
        _status_line(
            "neighbor", styler.paint(neighbor_role, neighbor), styler
        ),
        _status_line(
            "security",
            styler.paint(
                security_role,
                f"{world.security_rating}/{len(OBJECTIVE_ORDER)}",
            ),
            styler,
        ),
        _status_line("objectives", objective_text, styler),
    )


def flee_targets(world: World) -> tuple[Room, ...]:
    """Rooms the player can flee to from the active encounter."""

    encounter = world.encounter
    if encounter is None:
        return ()
    return tuple(
        room
        for room in ROOM_EXITS[encounter.room]
        if not (
            world.door is SurfaceState.BARRICADED
            and room is Room.APARTMENT
        )
    )


class Renderer:
    """Emit frames and informational output through one writer."""

    def __init__(self, write: Writer, styler: Styler = PLAIN) -> None:
        self.write = write
        self.styler = styler

    def emit(self, line: str = "") -> None:
        self.write(line + "\n")

    def frame(
        self,
        world: World,
        dfa_state: str,
        seed: int,
        effect: Effect | None = None,
    ) -> None:
        self.emit(self.styler.paint("title", "== TONIGHT, STAY INSIDE =="))
        time_text = f"{world.minutes_remaining:04d}"
        time_role = (
            "danger"
            if world.minutes_remaining <= 5
            else "warning"
            if world.minutes_remaining <= 15
            else None
        )
        if time_role is not None:
            time_text = self.styler.paint(time_role, time_text)
        self.emit(f"seed {hex16(seed)}   time {time_text}")
        self.emit()

        if effect is not None:
            self.emit(self.effect_text(effect))
        self.emit(
            "You are in the "
            + self.styler.paint("room", ROOM_NAMES[world.player_room])
            + "."
        )
        exits = ", ".join(
            ROOM_NAMES[room] for room in ROOM_EXITS[world.player_room]
        )
        self.emit("Exits: " + exits)
        items = _item_list(world, self.styler)
        self.emit("You see: " + (items if items else "nothing"))
        for hint in retrieval_hints(world):
            self.emit(self.styler.paint("muted", hint))
        self.emit()

        for line in map_lines(world, dfa_state, self.styler):
            self.emit(line)
        self.emit()

        for line in status_lines(world, dfa_state, self.styler):
            self.emit(line)

        if world.encounter is not None:
            self.emit()
            self._encounter_panel(world)

    def _encounter_panel(self, world: World) -> None:
        encounter = world.encounter
        assert encounter is not None
        if encounter.phase is EncounterPhase.SUBDUED:
            self._dialogue_panel(world)
            return

        self.emit(self.styler.paint("danger", "ENCOUNTER"))
        self.emit("The neighbor is here.")
        targets = flee_targets(world)
        if targets:
            exits = ", ".join(ROOM_NAMES[room] for room in targets)
            self.emit("Options: engage | flee <room>")
            self.emit("Exits: " + exits)
        else:
            self.emit("Options: engage (no escape)")
        bonus = max(
            (
                value
                for item, value in ITEM_BONUS.items()
                if item in world.inventory
            ),
            default=0,
        )
        if bonus:
            item = next(
                item
                for item, value in ITEM_BONUS.items()
                if value == bonus and item in world.inventory
            )
            self.emit(f"Item bonus: {ITEM_NAMES[item]} +{bonus} (target 10)")
        else:
            self.emit("Item bonus: none (target 10)")

    def _dialogue_panel(self, world: World) -> None:
        disposition = world.recruitment.disposition.value.lower()
        self.emit(self.styler.paint("warning", "NEIGHBOR"))
        self.emit("The neighbor is subdued but wary.")
        self.emit(f"Disposition: {disposition}")
        self.emit(f"Progress: {world.recruitment.talks}/5")
        options = "talk calm | talk apologize | talk reason | talk threaten"
        targets = flee_targets(world)
        if targets:
            exits = ", ".join(ROOM_NAMES[room] for room in targets)
            self.emit(f"Options: {options} | flee <room>")
            self.emit("Exits: " + exits)
        else:
            self.emit(f"Options: {options} (no escape)")

    def effect_text(self, effect: Effect) -> str:
        kind = effect.kind
        if kind == "moved" and effect.detail is not None:
            return f"You move to the {ROOM_NAMES[Room(effect.detail)]}."
        if kind == "took" and effect.detail is not None:
            return (
                f"You take the {ITEM_NAMES[Item(effect.detail)]}."
            )
        if kind == "took_back" and effect.detail is not None:
            item = Item(effect.detail)
            surface = "window" if item is Item.PANELS else "door"
            name = _display_name(item, surface)
            return self.styler.paint(
                "success",
                f"You take the {name} back from the {surface}.",
            )
        if kind == "talk_advanced" and effect.detail is not None:
            return self.styler.paint(
                "success",
                f"The neighbor is now {effect.detail.lower()}.",
            )
        if kind == "talk_stalled" and effect.detail is not None:
            return self.styler.paint(
                "muted",
                f"The neighbor remains {effect.detail.lower()}.",
            )
        if kind == "talk_regressed" and effect.detail is not None:
            return self.styler.paint(
                "warning",
                f"The neighbor is now {effect.detail.lower()}.",
            )
        if kind == "recruited":
            return self.styler.paint(
                "success", "The neighbor agrees to help you."
            )
        if kind == "used_couch":
            return self.styler.paint(
                "success", "You barricade the door with the couch."
            )
        if kind == "used_panels":
            return self.styler.paint(
                "success", "You barricade the window with the panels."
            )
        if kind == "used_screwdriver":
            return self.styler.paint(
                "success",
                "You unscrew the ladder. The fire escape is broken.",
            )
        if kind == "crafted_spear":
            return self.styler.paint("success", "You build a spear.")
        if kind == "waited":
            return self.styler.paint("muted", "You wait.")
        if kind == "encounter_started" and effect.detail is not None:
            return self.styler.paint(
                "danger",
                f"You enter the {ROOM_NAMES[Room(effect.detail)]}. "
                "The neighbor is here!",
            )
        if kind == "engage_won":
            return self.styler.paint(
                "success", "You overpower the neighbor. They are subdued."
            )
        if kind == "engage_lost" and effect.detail is not None:
            return self.styler.paint(
                "danger",
                "The neighbor drives you back to the "
                f"{ROOM_NAMES[Room(effect.detail)]}.",
            )
        if kind == "fled" and effect.detail is not None:
            return self.styler.paint(
                "warning",
                f"You flee to the {ROOM_NAMES[Room(effect.detail)]}.",
            )
        return ""

    def info(self, name: str, world: World, dfa_state: str) -> None:
        if name == "help":
            self.emit(self.styler.paint("heading", HELP_LINES[0]))
            for line in HELP_LINES[1:]:
                self.emit(line)
            return
        if name == "look":
            self._look(world, dfa_state)
            return
        if name == "inventory":
            self._inventory(world)
            return
        if name == "status":
            for line in status_lines(world, dfa_state, self.styler):
                self.emit(line)
            return
        raise ValueError(f"unknown info command {name!r}")

    def _look(self, world: World, dfa_state: str) -> None:
        self.emit(
            self.styler.paint(
                "heading",
                f"You are in the {ROOM_NAMES[world.player_room]}.",
            )
        )
        self.emit(ROOM_DESCRIPTIONS[world.player_room])
        exits = ", ".join(
            ROOM_NAMES[room] for room in ROOM_EXITS[world.player_room]
        )
        self.emit("Exits: " + exits)
        items = _item_list(world, self.styler)
        self.emit("You see: " + (items if items else "nothing"))
        for hint in retrieval_hints(world):
            self.emit(self.styler.paint("muted", hint))
        if _visible_neighbor(world, dfa_state) is world.player_room:
            self.emit(self.styler.paint("danger", "The neighbor is here."))

    def _inventory(self, world: World) -> None:
        if not world.inventory:
            self.emit("You are carrying nothing.")
            return
        self.emit("You are carrying:")
        for item in ITEM_ORDER:
            if item in world.inventory:
                self.emit("  - " + self.styler.paint("item", ITEM_NAMES[item]))

    def error(self, message: str) -> None:
        self.emit(self.styler.paint("error", message))

    def goodbye(self) -> None:
        self.emit(self.styler.paint("muted", "== goodbye =="))

    def ending(self, world: World) -> None:
        self.emit()
        if world.outcome is Outcome.VICTORY:
            self.emit(self.styler.paint("success", "== SURVIVED =="))
            self.emit("The police arrive and eliminate the entity.")
        else:
            self.emit(self.styler.paint("danger", "== THE ENTITY ARRIVES =="))
            self.emit("Your apartment was not secure enough.")
        self.emit(f"security {world.security_rating}/{len(OBJECTIVE_ORDER)}")
