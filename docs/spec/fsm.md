# The Neighbor controller and recruitment dialogue: DFAs

The autonomous NPC in *Tonight, Stay Inside* is driven by a deterministic
finite automaton. In the current design the Neighbor is a **roaming, non-hostile
NPC**, not the break-in threat. The entity from the emergency broadcast is a
narrative device: it has no controller, and the 90-minute timer is the only
game-over trigger. This file defines the automaton formally, states the rules
that keep it a genuine DFA, and explains the one place randomness enters.

The transition data itself lives in `data/neighbor.fsm` and `data/roll.table`.
Those two files are the source of truth; this document explains how to read
them and why they are shaped that way. Do not copy the table into this file —
it will drift. The separate recruitment conversation lives in
`data/dialogue.fsm` and is described below.

## Formal definition

```
M = (S, Σ, δ, s0, F)

S  = the states declared in data/neighbor.fsm
Σ  = the events declared in data/neighbor.fsm
δ  : S × Σ -> S        a total function, built from the two data files
s0 = ASLEEP
F  = { GONE }          terminal state
```

`δ` is total: every state has a transition for every event in Σ. This is
checked at load time and by `python/tools/validate_fsm.py`. A partial function
is not a DFA, and a missing entry is a bug rather than an "unknown event"
case.

Terminal states are absorbing: every event maps them to themselves.

`GONE` is terminal for the automaton, not a verdict for the game. When the
Neighbor leaves, the countdown continues and the player can finish their
objectives. `World.outcome` is set by the ending policy when the countdown
reaches zero.

The machine is frozen at **6 states, 8 events, and 48 transitions**. No states
or events are introduced for encounters, engagement, or recruitment; those are
world state (see "What is deliberately *not* in this DFA").

The Phase 5 revision removed the earlier break-in chain: `PROBING_DOOR`,
`PROBING_WINDOW`, `BREAKING_IN`, and `INSIDE` are gone, along with the
`SURFACE_*`, `PLAYER_HIDE`, `PLAYER_BARRICADE`, and `PLAYER_LOCK` events. The
Neighbor can no longer probe a surface, break in, or appear in the apartment.

## Where the randomness lives

The proposal says the Neighbor "moves to a random location by rolling a
number". That sentence, taken literally, describes a *probabilistic*
automaton, not a DFA — δ would no longer be a function.

The resolution is to keep the automaton deterministic and let the environment
supply the randomness:

1. The DFA decides **which behaviour** runs next. That is a plain table
   lookup, and it is what `data/neighbor.fsm` encodes.
2. When the DFA reaches `DECIDING`, the engine draws a d6 and feeds the result
   back in **as an input symbol**: `ROLL_1` … `ROLL_6`. The transitions out of
   `DECIDING` are in `data/roll.table`.

So `δ` remains a total function on a fixed alphabet, and the die is a
symbol generator rather than a hidden branch inside the transition function.
That is the honest formal description: a DFA with a deterministic control
policy over a randomly-generated input alphabet.

`DECIDING` never transitions back into `DECIDING`, so at most one die is
rolled per exploration turn. That invariant is what makes the RNG draw
schedule in `turn-order.md` predictable, and it is asserted at load time. A
separate room draw may follow at step 6; it is not a die.

## Two rules that keep it a DFA

### Guards are encoded in the alphabet, not in `if` statements

A DFA cannot ask "is the door barricaded?" — it has no memory and no
predicates. Writing `if (door.barricaded) ... else ...` inside the transition
function means you no longer have a transition *table*, and the three
implementations will drift.

Instead, the engine inspects the world *before* it feeds a symbol in, and
chooses the symbol. In Phase 5 the alphabet is small enough that the choice is
simple:

| World situation at end of turn | Symbol emitted |
|---|---|
| An accepted exploration action | `PLAYER_NOISE` |
| `wait`, or an encounter turn | no player symbol |
| Every exploration turn | `TURN_END` |

Encounter turns are handled outside the DFA entirely: they cost time but feed
the automaton nothing (see `turn-order.md`).

### Memory must be a state, not a variable

If the Neighbor needs to "remember that it already checked the door", that
memory belongs in `S` — for example `PROBING_DOOR` versus a hypothetical
`PROBING_DOOR_REPEAT`. Carrying it in a separate counter while the DFA reads
only the state name is how a project accidentally builds an NFA or a pushdown
automaton and then describes it as a DFA in the report.

If a counter is genuinely needed, encode it in the state name
(`STIRRING_2`) or promote the model to a transducer and say so.

## File format

Both data files use the same line-oriented format, chosen because it parses in
about twenty lines of standard library in Python, Java, and C++ — no JSON
library in any of them.

```
# comment
S <state> [start|terminal]
E <event>
T <state> <event|*> <next-state>
```

- `S` declares a state. At most one state may be marked `start`.
- `E` declares an event, extending the alphabet Σ.
- `T` declares a transition.
- `*` in the event column declares the state's **default** transition,
  equivalent to a `default:` arm in a switch. Explicit rows override it.
  Defaults are expanded at load time so the in-memory δ is still total.

`data/roll.table` uses the identical `T` syntax. It is kept separate only to
make the boundary between "AI policy" and "dice" visible; the loader merges
both files into one δ and rejects duplicate keys.

## Load-time validation

All of the following are errors, not warnings. They are implemented in
`python/tools/validate_fsm.py` and must be reimplemented identically in the
Java and C++ loaders.

1. Every state referenced by a `T` row is declared.
2. Every event referenced by a `T` row is declared (or is `*`).
3. No duplicate `(state, event)` row after merging both files.
4. δ is total over `S × Σ` once defaults are expanded.
5. Exactly one start state, and it is declared.
6. Every declared state is reachable from the start state. An unreachable
   state is either a spec bug or dead weight.
7. Every terminal state is absorbing.
8. `DECIDING` has exactly one transition per `ROLL_*` event, and none of them
   target `DECIDING`.

Checks 4 and 6 are the two that catch real mistakes: a total δ proves you
handled every combination, and reachability proves you did not invent a state
you can never enter.

## What is deliberately *not* in this DFA

**Room position.** The Neighbor moves to a random location on the map. Do not
add a room to the state set — that multiplies the table by the size of the map
for no analytical gain. Model it the way `DECIDING` is modelled: when the
policy says "move", the engine draws and picks from the set of rooms the
current state permits. The DFA decides *that* it moves and *which class* of
room; the die picks the instance.

`PROWLING` permits the common rooms; every other state permits none. Room
selection is part of the approved draw schedule: the engine draws a d6 at step
5 when the state is `DECIDING`, then draws a room index at step 6 when the
resulting state is `PROWLING`. The player's current room is excluded from the
candidate list so encounters stay player-initiated. See `turn-order.md`.

**Player state.** The player's position, inventory, and remaining barricades
are world state, not automaton state. They reach the automaton only through
the symbol the engine emits.

**Engagement and recruitment.** Whether an encounter has been won, how many
times the Neighbor has been talked down, and whether recruitment has succeeded
are world state. They are not DFA states or events in the Neighbor controller.
Engagement is resolved by the encounter system with a d20 check. The
conversation is driven by the separate dialogue DFA below. Once recruitment
succeeds, the engine stops moving the Neighbor and fixes `neighbor_room` to the
apartment.

## The dialogue DFA

Recruitment uses a **second** automaton, `data/dialogue.fsm`, loaded by
`tsi.fsm.load_dialogue`. It is independent of the Neighbor controller: the
Neighbor machine stays frozen at 6 states, 8 events, and 48 transitions.

```
D = (S_d, Σ_d, δ_d, s0_d, F_d)

S_d  = { HOSTILE, GUARDED, LISTENING, RECEPTIVE, TRUSTING, RECRUITED }
Σ_d  = { CALM, APOLOGIZE, REASON, THREATEN }
δ_d  : S_d × Σ_d -> S_d      total, with explicit rows overriding defaults
s0_d = HOSTILE
F_d  = { RECRUITED }         terminal, absorbing
```

The player's `talk <approach>` maps directly to one symbol. The right approach
for the current disposition advances one state, every other non-threatening
approach stalls, and `THREATEN` regresses one state:

| State | Advance | Stall | Regress |
|---|---|---|---|
| `HOSTILE` | `APOLOGIZE` | `CALM`, `REASON`, `THREATEN` | — |
| `GUARDED` | `CALM` | `APOLOGIZE`, `REASON` | `THREATEN` |
| `LISTENING` | `APOLOGIZE`, `REASON` | `CALM` | `THREATEN` |
| `RECEPTIVE` | `CALM`, `REASON` | `APOLOGIZE` | `THREATEN` |
| `TRUSTING` | `APOLOGIZE`, `REASON` | `CALM` | `THREATEN` |
| `RECRUITED` | — | all events | — |

Five successful advances reach `RECRUITED`. The dialogue state is stored as
`World.recruitment.disposition`; `Recruitment.talks` is derived from it, so the
automaton state remains the single source of truth. `THREATEN` from `HOSTILE`
stalls rather than moving below the start state.

`python/tools/validate_fsm.py data/dialogue.fsm --dump` validates and prints the
machine.

## Draft status

The transitions currently in `data/neighbor.fsm` are a **working draft** so the
engine has something total and reachable to run against. They are not
balanced, and they are not derived from a design document. The team should
tune them deliberately and record the reasoning, because "why does noise keep
it prowling" is exactly the question a panel will ask.
