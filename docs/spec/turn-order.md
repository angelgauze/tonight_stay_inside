# Turn order and the RNG draw schedule

Identical PRNGs are necessary but not sufficient for identical playthroughs.
If one implementation draws a die only when the door is locked and another
draws it every turn, the two games diverge on the first turn the condition
differs — even though the generator is perfect.

So the number and order of random draws per turn is part of the spec.

## The pipeline

Step 0 is the main menu (`docs/spec/menu.md`). It selects `Play` or `Exit`,
emits no randomness, and does not touch world state. Only `Play` enters the
turn pipeline below.

Before the first turn, render one frame at turn `0000`.

One turn is exactly these steps, in this order:

| Step | Action | Draws |
|------|--------|-------|
| 1 | Read one line of input; lex and parse it. | 0 |
| 2 | Classify it. Informational commands (`help`, `look`, `inventory`, `status`) print their own output and re-prompt; invalid or impossible input re-prompts; `quit` prints `== goodbye ==` and exits. None of these is a turn. Otherwise apply the action to world state and increment the turn counter by one. | 0 |
| 3 | Emit the player-action symbol (`PLAYER_NOISE`, `PLAYER_HIDE`, `PLAYER_BARRICADE`, `PLAYER_LOCK`) to δ. `wait` skips this step. | 0 |
| 4 | Emit the end-of-turn symbol: `TURN_END`, or `SURFACE_OPEN` / `SURFACE_SECURED` / `SURFACE_BARRICADED` if a probe is in progress (see below and `fsm.md`). | 0 |
| 5 | While the current state is `DECIDING`: draw one d6, map it to `ROLL_1` … `ROLL_6`, emit that symbol to δ. | 1 |
| 6 | If the current state is `PROWLING`: draw one room index and move the Neighbor (see below). | 1 |
| 7 | Render the frame. | 0 |
| 8 | Apply the ending policy (deferred in Phase 4; see below). | 0 |

`quit` is a valid, non-turn-consuming terminal command: it exits at step 2, so
steps 3–8 do not run, no DFA event is emitted, and the turn counter does not
advance.

Informational commands never render a frame, so the one-frame-per-turn rule
below still holds.

### Choosing the `SURFACE_*` symbol

The engine needs to know *which* surface is being tested and *what state* that
surface is in. The first comes from the current DFA state, read after step 3:

| Current state | Surface tested |
|---|---|
| `PROBING_DOOR` | the door |
| `PROBING_WINDOW` | the window |
| `BREAKING_IN` | the surface recorded when the machine entered `BREAKING_IN` |
| anything else | none; emit `TURN_END` |

The second comes from world state: `open`, `secured`, or `barricaded`. The
engine records the surface as `forced_surface` when a surface symbol moves the
machine into `BREAKING_IN`; that record is world state, not automaton state.

### The invariant

**At most one d6 and at most one room draw per completed turn.**

- The d6 is drawn at step 5 if and only if the state is `DECIDING`.
- The room index is drawn at step 6 if and only if the state after step 5 is
  `PROWLING`.
- The order is always d6 first, then room. A turn contains both draws only
  when the d6 result is `ROLL_5`.

Because `DECIDING` never transitions to itself, the `while` in step 5 executes
at most once. This is enforced by validation rule 8 in `fsm.md`, not by trust.
`rng.below(n)` consumes exactly one 64-bit draw even when `n` is 1, so step 6
always advances the stream once when it runs.

The practical consequence: the draw schedule is a pure function of the
sequence of symbols already fed in, which is itself a pure function of the
player's script. Two implementations that agree on δ and on the room graph
therefore agree on every draw, forever.

Do not add a draw inside a rendering or helper function. Any new draw must be
added to this table first, with an explicit condition, and the golden fixtures
regenerated.

### Neighbor room movement

The Neighbor's physical room is world state, not DFA state. Step 6 runs on
**every** completed turn whose post-step-5 state is `PROWLING`, including turns
where the Neighbor was already prowling.

`COMMON_ROOMS` is the canonical order `laundry, roof, reception, janitor`.
Candidates are:

- all four common rooms when `neighbor_room` is `None`;
- otherwise the adjacent common rooms, filtered in `COMMON_ROOMS` order.

`index = rng.below(len(candidates))`, then
`neighbor_room = candidates[index]`. The current room is never a candidate, so
the Neighbor always moves. The Neighbor stays out of the apartment until
`INSIDE`.

The room graph is:

| Room | Exits |
|---|---|
| Apartment | Laundry, Janitor |
| Laundry | Apartment, Roof, Reception |
| Roof | Laundry, Janitor |
| Reception | Laundry, Janitor |
| Janitor | Apartment, Roof, Reception |

When the state is not `PROWLING`, the Neighbor's physical room follows the
DFA: `None` while distant, probing, breaking in, retreating, or gone, and
`apartment` only in `INSIDE`.

### Terminal gating

`GONE` and `INSIDE` are DFA terminal states. They are not the game's
victory/defeat verdict. In Phase 4 the engine exposes a terminal flag and
leaves `World.outcome` as `playing`; the ending policy at step 8 is deferred.

Once the DFA is terminal, `submit()` rejects every gameplay command (`wait`,
`go`, `take`, `use`, `talk`) with a fixed terminal result. It does not change
the world, the turn counter, the DFA state, or the PRNG, and it emits no
symbols or draws. Informational commands and `quit` still work, so the player
is never trapped. Repeated gameplay submissions return the same terminal
result.

## Slice 1 initial state

The demo starts from exactly this state. These values are normative: they define
the prologue frame at turn `0000` and every Slice 1 golden transcript.

| Element | Initial value |
|---|---|
| Player room | `apartment` |
| Door | `open` |
| Window | `secured` |
| Couch | in the apartment, not carried |
| Inventory | empty |
| Neighbor position | outside |
| DFA state | `ASLEEP` |
| Turn | `0` |
| Uninstalled barricade resources | `1` (the couch) |

Slice 1 has no turn limit. In Phase 4 the DFA reaches `GONE` or `INSIDE` and
the engine exposes a terminal flag; mapping those states to victory or defeat
is the ending policy, which is deferred. `quit` still ends the run.

Phase 4 never writes `World.outcome`; it remains `playing`. The DFA terminal
flag is separate from the eventual victory/defeat policy.

## Rendering

- Exactly one frame per turn, emitted at step 7, plus the prologue frame at
  turn `0000`. No partial frames, no incremental redraw during a turn.
- Informational commands do not render a frame; they print their own output and
  re-prompt.
- The frame starts with a fixed header:

  ```
  == TONIGHT, STAY INSIDE ==
  seed 000000000000002a   turn 0007
  ```

  Seed as 16 lowercase hex digits, turn as 4 decimal digits, both zero-padded
  by hand.
- Status lines, in this fixed order and with these fixed labels:

  ```
  you       apartment
  door      open
  window    secured
  barricades 1
  neighbor  distant
  ```

  `you` is the player's current room. `door` and `window` take the values
  `open`, `secured`, or `barricaded`. `barricades` is the number of usable
  barricade resources that have not yet been installed; taking a resource does
  not decrease it, installing it does. `neighbor` is the observable state
  described below.
- A blank line, then the literal prompt `> `, with no trailing newline.
- The Neighbor's *internal* state is hidden from the player. The automaton is
  revealed only by `--dump-fsm`, because the game is about inference.

### Neighbor observable state

The `neighbor` line reports what the player can perceive, not the DFA state:

| Line | DFA state(s) |
|---|---|
| `distant` | `ASLEEP`, `STIRRING` |
| `roaming` | `PROWLING` |
| `at the door` | `PROBING_DOOR`, `BREAKING_IN` at the door |
| `at the window` | `PROBING_WINDOW`, `BREAKING_IN` at the window |
| `retreating` | `RETREAT` |
| `gone` | `GONE` |
| `inside` | `INSIDE` |

`PROWLING` is the Neighbor's roaming state. The engine owns its physical room
and moves it through the building; the line must describe where it actually is
and must never report `distant` while the Neighbor is moving. Phase 4 tracks
the room but leaves the final wording to the renderer phase.

Nothing that varies between runs may appear: no timestamps, no durations, no
PID, no locale-formatted numbers.

## The `--dump-fsm` interface

`--dump-fsm` prints the expanded transition table and exits. It is the only
debugging and educational interface that reveals the automaton; there is no
in-game command for it.

The output uses the same line format as the source files, after defaults are
expanded, with states, events, and rows in a fixed deterministic order:

```
S ASLEEP start
...
E PLAYER_BARRICADE
...
T ASLEEP PLAYER_BARRICADE STIRRING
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
| `--script <file>` | Read commands from a file instead of stdin. |
| `--no-color` | Disable ANSI escapes. Implied when stdout is not a TTY, and by `NO_COLOR`. |
| `--sound` | Force menu audio on, even with a script. `--no-sound` still wins. |
| `--no-sound` | Disable menu audio. Implied by `NO_SOUND` and by scripted runs. |
| `--dump-sounds` | Suppress game rendering and print the sound-event trace. Used by the parity harness. |
| `--dump-fsm` | Print the expanded transition table and exit. Used by the parity harness and as the teaching interface. (Not implemented yet; exits with an error.) |

Scripted runs suppress the intro entirely: it is neither rendered nor read, so
no ENTER token is consumed from the script and the first game frame follows
`== starting game ==` directly.

Without `--script` and `--seed` there is no way to diff three programs, so
these are not conveniences — they are the test interface.
