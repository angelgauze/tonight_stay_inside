# Rendering, colour, and the turn-loop interface

The renderer is a pure presentation layer. It reads a `World` snapshot and the
current DFA state; it never mutates world state, consumes randomness, feeds the
Neighbor automaton, or writes anything the engine can observe.

All output still goes through the single UTF-8 writer described in
`parity.md`. The renderer adds no timestamps, locale formatting, or
implementation-specific detail.

## One frame per turn

The prologue frame is rendered at minute `0090`. After that, exactly one frame
is rendered for each accepted exploration or encounter action. Informational
commands print their own output and do not render a frame.

A frame has these sections, in order:

1. the title line;
2. the seed and clock line;
3. a blank line;
4. the action-feedback line, when the turn produced an effect;
5. the current room, exits, and visible items;
6. a blank line;
7. the building map;
8. a blank line;
9. the status block;
10. a blank line and the encounter panel, when an encounter is active.

The header is fixed:

```text
== TONIGHT, STAY INSIDE ==
seed 000000000000002a   time 0090
```

The seed is 16 lowercase hexadecimal digits. The clock is four decimal digits
and is clamped at `0000`.

## The building map

The map preserves the connectivity in `AGENTS.md`:

```text
                                                       ______
______________________________________________________/_|||||_______
|[O][O][O][O][O][O][O] |                |                    |     |
|                      |                |                    |     |
|       Laundry        |                |  Your Apartment @  |     |
|                      |                |                    |     |
|___\_/____\ __________|________________|________\  _________|     |
                                                                   |
 ___________\  _  Roof   \___________________________________      |
|   Reception   |______|   Janitor's    |                    |     |
|__]    ______  |______|     Closet     |                    |     |
|__]   /        |______|                |                    |     |
|__]            |______|                |                    |     |
|__]____________|______|________________|____________________|     |
@ you    0^0 neighbor
```

`@` marks the player's room and `0^0` marks the Neighbor. The legend is always
printed, even when neither marker is present.

The Neighbor marker follows the visibility rule:

- once the Neighbor is recruited, always show `0^0` in the apartment;
- otherwise show `0^0` when the DFA state is `PROWLING` and `neighbor_room` is
  set;
- hide it for every other DFA state.

The marker therefore says where the Neighbor is, but not what the DFA will do
next. `distant`, `roaming`, `retreating`, `gone`, and `recruited` are the only
observable status words.

Room names are centred inside their spaces; `Janitor's Closet` spans two lines.
The laundry machines are fixed scenery and do not change with world state.

## The status block

The status block is exactly these seven lines, in this order:

```text
you       <room>
door      <open|secured|barricaded>
window    <open|secured|barricaded>
barricades <count>
neighbor  <distant|roaming|retreating|gone|recruited>
security  <completed>/5
objectives [x] door  [ ] window  [x] ladder  [x] spear  [ ] neighbor
```

`security` counts completed objectives, not raw tasks; the threshold for
survival is 3. All five objectives are reachable, so the maximum is 5 and the
denominator is 5.

The objective list is always printed in this canonical order:

```text
door, window, ladder, spear, neighbor
```

A completed objective is shown as `[x]`; an incomplete one as `[ ]`.

## Visible items and retrieval hints

The room summary lists items in the current room. While the player is in the
apartment, items installed on its surfaces are listed after the room items in
canonical item order, with their surface:

```text
You see: couch (on door), barricade (on window)
```

The installed window barricade is the panels item, so it is displayed as
`barricade`. A hint line follows the item list while the player can recover an
installed item:

```text
Hint: take couch to take it back from the door.
Hint: take barricade to take it back from the window.
```

When both are installed the hint collapses to one line:

```text
Hint: take couch or take barricade to take them back.
```

`look` shows the same visible-item list and hint.

## Action feedback

The engine returns a structured `Effect` with each accepted turn. The renderer
maps it to prose:

| Effect | Line |
|---|---|
| `moved` | `You move to the <room>.` |
| `took` | `You take the <item>.` |
| `took_back` | `You take the couch back from the door.` / `You take the barricade back from the window.` |
| `used_couch` | `You barricade the door with the couch.` |
| `used_panels` | `You barricade the window with the panels.` |
| `used_screwdriver` | `You unscrew the ladder. The fire escape is broken.` |
| `crafted_spear` | `You build a spear.` |
| `waited` | `You wait.` |
| `encounter_started` | `You enter the <room>. The neighbor is here!` |
| `engage_won` | `You overpower the neighbor. They are subdued.` |
| `engage_lost` | `The neighbor drives you back to the <room>.` |
| `talk_advanced` | `The neighbor is now <disposition>.` |
| `talk_stalled` | `The neighbor remains <disposition>.` |
| `talk_regressed` | `The neighbor is now <disposition>.` |
| `recruited` | `The neighbor agrees to help you.` |
| `fled` | `You flee to the <room>.` |

The engine never returns prose for these outcomes. Keeping the effect
structured means the renderer can colour it without the engine knowing about
ANSI escapes.

## Informational commands

`help`, `look`, `inventory`, and `status` do not consume time and do not render
a frame.

- `help` prints the command list, including the three-minute cost of
  exploration actions, the one-minute encounter rounds, and the four `talk`
  approaches.
- `look` prints the room name, a one-line description, exits, visible items,
  retrieval hints, and whether the Neighbor is in the room.
- `inventory` prints carried items in canonical item order, or
  `You are carrying nothing.`
- `status` prints only the seven status lines, without the frame header or
  map.

## Encounter panel

While `World.encounter` is set in the `HOSTILE` phase, the frame ends with:

```text
ENCOUNTER
The neighbor is here.
Options: engage | flee <room>
Exits: <adjacent rooms>
Item bonus: <item> +<n> (target 10)
```

The exits list excludes the apartment when the door is barricaded. If the
player carries no bonus item, the last line is
`Item bonus: none (target 10)`. The highest applicable item bonus is shown;
bonuses never stack.

After a won engagement the panel switches to the `SUBDUED` dialogue view:

```text
NEIGHBOR
The neighbor is subdued but wary.
Disposition: <hostile|guarded|listening|receptive|trusting>
Progress: <n>/5
Options: talk calm | talk apologize | talk reason | talk threaten | flee <room>
Exits: <adjacent rooms>
```

The disposition is the current dialogue-DFA state. `Progress` is the derived
successful-talk rank (`hostile` 0 through `recruited` 5); recruitment ends the
encounter, so the `recruited` state is not shown in this panel. The panel does
not reveal a hidden Neighbor intention.

## Endings

When the outcome is no longer `PLAYING`, the frame is followed by exactly one
ending block:

```text
== SURVIVED ==
The police arrive and eliminate the entity.
security 4/5
```

or:

```text
== THE ENTITY ARRIVES ==
Your apartment was not secure enough.
security 0/5
```

The ending block is shown once. Gameplay commands afterwards are rejected with
`error: the game is over`; informational commands and `quit` still work.

## Colour

Colour is a presentation-only side channel. It is applied by semantic role,
never by hard-coded escape sequence at a call site. The roles are:

| Role | Used for |
|---|---|
| `title` | the game title and menu banner |
| `heading` | room names, menu rows, intro headings |
| `prompt` | prompt labels |
| `error` | parser and engine errors, menu errors |
| `success` | completed objectives and successful actions |
| `warning` | time pressure, retreating Neighbor, barricade warnings |
| `danger` | the Neighbor, encounters, defeat |
| `muted` | map boxes, labels, quiet feedback |
| `player` | the `@` marker |
| `neighbor` | the `0^0` marker |
| `item` | item names |
| `room` | room names in status and summaries |

The palette uses only 8/16-colour SGR sequences. It does not use 256-colour or
truecolour, so the same bytes work in every terminal the game targets.

Colour is disabled by any of:

- `--no-color`;
- `--script`;
- `--dump-sounds`;
- `--dump-fsm`;
- the `NO_COLOR` environment variable, when non-empty;
- `TERM=dumb`;
- stdout not being a TTY.

`--no-color` wins over every other condition. Scripted runs and golden
transcripts therefore never contain escape bytes, and colour can never affect
cross-language parity.

## Script compatibility

`--script <file>` runs the whole program: the menu, then the game, reading one
token per line. Scripted runs suppress the intro, so no ENTER token is
consumed.

Menu-only tests use:

```text
--script <file> --menu-only
```

`--menu-only` stops after the menu selection and is accepted, but ignored, by
the Java and C++ builds until their turn loops are ported. This keeps the
existing menu goldens and parity cases byte-identical while giving Python a
scripted full-game interface.

## Determinism checklist

- Build every line in a fixed order.
- Iterate canonical tuples, never sets or hash maps.
- Format the seed and clock by hand.
- Do not draw from the PRNG while rendering.
- Do not let colour, screen clearing, or TTY detection change the logical
  line sequence.
