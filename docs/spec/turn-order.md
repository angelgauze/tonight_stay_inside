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

One turn is exactly these steps, in this order:

| Step | Action | Draws |
|------|--------|-------|
| 1 | Read one line of input; lex and parse it. | 0 |
| 2 | Apply the player's action to world state. Invalid commands re-prompt and do **not** advance the turn. | 0 |
| 3 | Emit the player-action symbol (`PLAYER_NOISE`, `PLAYER_HIDE`, `PLAYER_BARRICADE`, `PLAYER_LOCK`) to δ. | 0 |
| 4 | Emit the end-of-turn symbol: `TURN_END`, or `SURFACE_OPEN` / `SURFACE_SECURED` / `SURFACE_BARRICADED` if a probe is in progress (see `fsm.md`). | 0 |
| 5 | While the current state is `DECIDING`: draw one d6, map it to `ROLL_1` … `ROLL_6`, emit that symbol to δ. | 1 |
| 6 | Render the frame. | 0 |
| 7 | If the state is terminal (`GONE`, `INSIDE`), end the game. | 0 |

### The invariant

**At most one draw per turn, and it happens at step 5 if and only if the state
is `DECIDING`.**

Because `DECIDING` never transitions to itself, the `while` in step 5 executes
at most once. This is enforced by validation rule 8 in `fsm.md`, not by trust.

The practical consequence: the draw schedule is a pure function of the
sequence of symbols already fed in, which is itself a pure function of the
player's script. Two implementations that agree on δ therefore agree on every
die roll, forever.

If a later feature needs a second draw — room selection, loot, a critical hit —
it must be added to this table **first**, with an explicit condition, and the
golden fixtures regenerated. Do not add a draw inside a rendering or helper
function.

## Rendering

- Exactly one frame per turn, emitted at step 6. No partial frames, no
  incremental redraw during a turn.
- The frame starts with a fixed header:

  ```
  == TONIGHT, STAY INSIDE ==
  seed 000000000000002a   turn 0007
  ```

  Seed as 16 lowercase hex digits, turn as 4 decimal digits, both zero-padded
  by hand.
- Status lines, in a fixed order: player position, surface states, barricades
  remaining, then the Neighbor's observable state.
- A blank line, then the prompt `> `.
- The Neighbor's *internal* state is hidden from the player by default. It is
  revealed only by `debug fsm` (see below), because the game is about
  inference.

Nothing that varies between runs may appear: no timestamps, no durations, no
PID, no locale-formatted numbers.

## The `debug fsm` command

Prints, in a fixed format:

```
state   PROBING_DOOR
last    PROWLING --TURN_END--> DECIDING --ROLL_3--> PROBING_WINDOW
alphabet 14 events, 10 states, delta total: yes
```

This is the feature that makes the repository usable as a teaching aid, which
the proposal promises. It is also the cheapest possible debugging tool for
parity failures: when two implementations disagree, dumping the state and the
last transition on both sides localises the bug in one turn instead of one
afternoon.

## Scripted input

Every implementation must accept:

| Flag | Purpose |
|------|---------|
| `--seed <hex>` | Set the PRNG seed. Default: a fixed constant, not the clock. |
| `--script <file>` | Read commands from a file instead of stdin. |
| `--no-color` | Disable ANSI escapes. Implied when stdout is not a TTY, and by `NO_COLOR`. |
| `--sound` | Force menu audio on, even with a script. `--no-sound` still wins. |
| `--no-sound` | Disable menu audio. Implied by `NO_SOUND` and by scripted runs. |
| `--dump-sounds` | Suppress game rendering and print the sound-event trace. Used by the parity harness. |
| `--dump-fsm` | Print the expanded transition table and exit. Used by the parity harness. (Not implemented yet; exits with an error.) |

Without `--script` and `--seed` there is no way to diff three programs, so
these are not conveniences — they are the test interface.
