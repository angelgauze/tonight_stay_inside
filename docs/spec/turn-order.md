# Turn order, the clock, and the RNG draw schedule

Identical PRNGs are necessary but not sufficient for identical playthroughs.
If one implementation draws a die only when the door is locked and another
draws it every turn, the two games diverge on the first turn the condition
differs — even though the generator is perfect.

So the number and order of random draws per turn is part of the spec.

## The clock

Game time is measured in **minutes**. The player starts with **90 minutes**.
The ending check runs when the countdown reaches zero.

| Event | Cost |
|---|---|
| Accepted exploration action (`go`, `take`, `use`, `craft`, `wait`) | 3 minutes |
| Normal encounter round (`engage`, win or loss) | 1 minute |
| `talk <approach>` (subdued encounter only) | 1 minute |
| Flee (`flee <room>`) | 2–3 minutes, total for the round |
| Lost engagement | 8–10 minutes, total for the round |

The countdown is clamped at zero. A single action can therefore end the run.

The Neighbor receives **one DFA update per accepted exploration action**, not
one per minute. Encounter turns and encounter-trigger turns update the DFA not
at all. This keeps a three-minute action from giving the Neighbor three
updates.

## The exploration pipeline

Step 0 is the main menu (`docs/spec/menu.md`). It selects `Play` or `Exit`,
emits no randomness, and does not touch world state. Only `Play` enters the
turn pipeline below.

Before the first turn, render one frame at minute `0090`.

One exploration turn is exactly these steps, in this order:

| Step | Action | Draws |
|------|--------|-------|
| 1 | Read one line of input; lex and parse it. | 0 |
| 2 | Classify it. Informational commands (`help`, `look`, `inventory`, `status`) print their own output and re-prompt; invalid or impossible input re-prompts; `quit` prints `== goodbye ==` and exits. None of these is a turn. Otherwise apply the action to world state and subtract its minutes. | 0 |
| 3 | Emit the player-action symbol: `PLAYER_NOISE` for `go`, `take`, `use`, `craft`; nothing for `wait`. | 0 |
| 4 | Emit `TURN_END`. | 0 |
| 5 | While the current state is `DECIDING`: draw one d6, map it to `ROLL_1` … `ROLL_6`, emit that symbol to δ. | 1 |
| 6 | If the current state is `PROWLING`: draw one room index and move the Neighbor (see below). | 1 |
| 7 | Render the frame. | 0 |
| 8 | Apply the ending policy if the countdown is zero (see below). | 0 |

`quit` is a valid, non-turn-consuming terminal command: it exits at step 2, so
steps 3–8 do not run, no DFA event is emitted, and the clock does not advance.

Informational commands never render a frame, so the one-frame-per-turn rule
below still holds.

## The encounter pipeline

An encounter begins when the player enters a common room the Neighbor occupies
while the DFA is `PROWLING`. If the Neighbor has already been recruited, no
encounter starts. An encounter has two phases: `HOSTILE` and `SUBDUED`. A
returning player whose engagement was already won starts directly in `SUBDUED`.

**Trigger turn.** The `go` action costs its normal 3 minutes. The player enters
the room, `World.encounter` is set, and steps 3–6 are skipped: no symbol is
fed, no d6 is drawn, and no room is drawn. The Neighbor stays where it is.

**Encounter rounds.** While `World.encounter` is set, every gameplay command
other than the actions allowed in the current phase is rejected with
`error: deal with the neighbor first`. Each accepted round costs time and
skips the DFA entirely.

| Action | Phase | Cost | Draws | Outcome |
|---|---|---|---|---|
| `engage` | hostile | 1 minute | `d20 = below(20) + 1`; on a loss, also `loss = below(3) + 8` | `d20 + highest item bonus >= 10` wins and moves the encounter to `SUBDUED`; otherwise the player loses 8–10 minutes and is returned to the room they entered from. |
| `talk <approach>` | subdued | 1 minute | none | Steps the dialogue DFA. The right approach advances, a neutral approach stalls, and `threaten` regresses. The fifth advance recruits the Neighbor and ends the encounter. |
| `flee <room>` | either | `flee = below(2) + 2` | one flee draw | The player moves to the chosen adjacent room. The Neighbor stays in the encounter room. A won engagement is preserved. |

A win keeps the Neighbor in the room (`neighbor_room` is unchanged) and leaves
the DFA `PROWLING`; the encounter stays open in `SUBDUED` until the player
talks the Neighbor down or flees. Reaching `RECRUITED` ends the encounter and
completes the recruitment objective. No symbol is fed at encounter end.

`engage` is rejected during `SUBDUED` with
`error: the neighbor is already subdued`; `talk` is rejected during `HOSTILE`
with `error: subdue the neighbor first`. `engage` and `flee` outside an
encounter are rejected. Fleeing to a non-adjacent room, or through a barricaded
apartment door, is rejected and costs nothing. If every exit is blocked the
player must engage.

## The draw invariant

| Turn type | Draws, in order |
|---|---|
| Exploration | d6 (only if the post-`TURN_END` state is `DECIDING`), then room (only if the post-roll state is `PROWLING` and the Neighbor is not recruited) |
| Encounter trigger | none |
| `engage` win | d20 |
| `engage` loss | d20, then loss (8–10) |
| `talk` | none |
| `flee` | flee (2–3) |

No turn mixes exploration draws with encounter draws.

- The d6 is drawn at step 5 if and only if the state is `DECIDING`.
- The room index is drawn at step 6 if and only if the state after step 5 is
  `PROWLING` and the Neighbor is not recruited.
- The order is always d6 first, then room.

Because `DECIDING` never transitions to itself, the `while` in step 5 executes
at most once. This is enforced by validation rule 8 in `fsm.md`, not by trust.
`rng.below(n)` consumes exactly one 64-bit draw even when `n` is 1, so a room
draw always advances the stream once when it runs.

The practical consequence: the draw schedule is a pure function of the
sequence of symbols already fed in, which is itself a pure function of the
player's script. Two implementations that agree on δ and on the room graph
therefore agree on every draw, forever.

Do not add a draw inside a rendering or helper function. Any new draw must be
added to this table first, with an explicit condition, and the golden fixtures
regenerated.

### Neighbor room movement

The Neighbor's physical room is world state, not DFA state. Step 6 runs on
**every** completed exploration turn whose post-step-5 state is `PROWLING`,
including turns where the Neighbor was already prowling — unless the Neighbor
has been recruited.

Once `recruitment.recruited` is true, the Neighbor always remains in the
apartment. Step 6 sets `neighbor_room = Room.APARTMENT` and draws no room index,
regardless of the DFA state. This is the only movement exception.

`COMMON_ROOMS` is the canonical order `laundry, roof, reception, janitor`.
Candidates are:

- all four common rooms when `neighbor_room` is `None`;
- otherwise the adjacent common rooms, filtered in `COMMON_ROOMS` order.

The player's current room is always removed from the candidate list, so the
Neighbor never walks into the player's room and encounters stay
player-initiated. At least one candidate always remains: every common room has
two common neighbours, and the outside case starts with four.

`index = rng.below(len(candidates))`, then
`neighbor_room = candidates[index]`. The current room is never a candidate, so
the Neighbor always moves.

The room graph is:

| Room | Exits |
|---|---|
| Apartment | Laundry, Janitor |
| Laundry | Apartment, Roof, Reception |
| Roof | Laundry, Janitor |
| Reception | Laundry, Janitor |
| Janitor | Apartment, Roof, Reception |

When the state is not `PROWLING` and the Neighbor is not recruited, the
Neighbor's physical room is `None`.

## Ending policy

When the countdown reaches zero, the ending check runs once:

- `security_rating >= 3` → `Outcome.VICTORY` (the police arrive).
- otherwise → `Outcome.DEFEAT` (the entity reaches the apartment).

Recruitment is reachable, so the maximum rating is 5; the threshold is still 3.

Once `Outcome` is no longer `PLAYING`, `submit()` rejects every gameplay
command (`wait`, `go`, `take`, `use`, `talk`, `engage`, `flee`) with a fixed
terminal result. It does not change the world, the DFA state, or the PRNG, and
it emits no symbols or draws. Informational commands and `quit` still work, so
the player is never trapped.

`GONE` is a DFA terminal state, but it does **not** end the run. The countdown
continues and the player can finish objectives with no further encounters.

## Initial state

The demo starts from exactly this state. These values are normative: they
define the prologue frame at minute `0090` and every golden transcript.

| Element | Initial value |
|---|---|
| Player room | `apartment` |
| Door | `open` |
| Window | `secured` |
| Couch | in the apartment, not carried |
| Inventory | empty |
| Neighbor position | outside |
| DFA state | `ASLEEP` |
| Minutes remaining | `90` |
| Uninstalled barricade resources | `1` (the couch) |

## Rendering

- Exactly one frame per turn, emitted at step 7, plus the prologue frame at
  minute `0090`. No partial frames, no incremental redraw during a turn.
- Informational commands do not render a frame; they print their own output and
  re-prompt.
- The frame starts with a fixed header:

  ```
  == TONIGHT, STAY INSIDE ==
  seed 000000000000002a   time 0090
  ```

  Seed as 16 lowercase hex digits, remaining minutes as 4 decimal digits, both
  zero-padded by hand.
- Status lines, in this fixed order and with these fixed labels:

  ```
  you       apartment
  door      open
  window    secured
  barricades 1
  neighbor  distant
  security  0/5
  objectives [ ] door  [ ] window  [ ] ladder  [ ] spear  [ ] neighbor
  ```

  `you` is the player's current room. `door` and `window` take the values
  `open`, `secured`, or `barricaded`. `barricades` is the number of usable
  barricade resources that have not yet been installed; taking a resource does
  not decrease it, installing it does. `neighbor` is the observable state
  described below. `security` is the completed-objective count out of five;
  `objectives` uses the canonical order `door, window, ladder, spear, neighbor`.
- A blank line, then the prompt label from `data/prompts.txt` followed by
  ` > `, with no trailing newline. The shipped game label is `command`, so the
  visible prompt is `command > `.
- The building map and encounter panel are specified in `rendering.md`.
- The Neighbor's *internal* state is hidden from the player. The automaton is
  revealed only by `--dump-fsm`, because the game is about inference.

### Neighbor observable state

The `neighbor` line reports what the player can perceive, not the DFA state:

| Line | DFA state(s) |
|---|---|
| `distant` | `ASLEEP`, `STIRRING` |
| `roaming` | `PROWLING` |
| `retreating` | `RETREAT` |
| `gone` | `GONE` |

`PROWLING` is the Neighbor's roaming state. The engine owns its physical room
and moves it through the building; the line must describe where it actually is
and must never report `distant` while the Neighbor is moving.

Nothing that varies between runs may appear: no timestamps, no durations, no
PID, no locale-formatted numbers.

## The `--dump-fsm` interface

`--dump-fsm` prints the expanded transition table and exits. It is the only
debugging and educational interface that reveals the automaton; there is no
in-game command for it.

The output uses the loader's canonical serialisation, after defaults are
expanded, with states, events, and rows in a fixed deterministic order:

```
state ASLEEP start
state STIRRING
...
event PLAYER_NOISE
event TURN_END
...
delta ASLEEP PLAYER_NOISE STIRRING
...
```

`tests/parity/dfa.txt` is the committed copy of this output. Two
implementations that dump different tables have different automata, which
localises a parity failure immediately.

## Scripted input

Every implementation must accept:

| Flag | Purpose |
|------|---------|
| `--seed <hex>` | Set the PRNG seed. Default: `0x000000000000002a` (42), a fixed constant, never the clock. |
| `--script <file>` | Read commands from a file instead of stdin. Runs the menu and then the game. |
| `--menu-only` | Stop after the menu selection. Used by the menu golden and parity cases. Accepted and ignored by the Java/C++ builds until their turn loops are ported. |
| `--no-color` | Disable ANSI escapes. Implied when stdout is not a TTY, and by `NO_COLOR`. |
| `--sound` | Force menu audio on, even with a script. `--no-sound` still wins. |
| `--no-sound` | Disable menu audio. Implied by `NO_SOUND` and by scripted runs. |
| `--dump-sounds` | Suppress game rendering and print the sound-event trace. Used by the parity harness. |
| `--dump-fsm` | Print the expanded transition table and exit. Used by the parity harness and as the teaching interface. |

Scripted runs suppress the intro entirely: it is neither rendered nor read, so
no ENTER token is consumed from the script and the first game frame follows
`== starting game ==` directly. With `--menu-only`, the program stops after the
selection line instead.

Without `--script` and `--seed` there is no way to diff three programs, so
these are not conveniences — they are the test interface.
