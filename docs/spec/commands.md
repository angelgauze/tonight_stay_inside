# Command input: a DFA lexer

Player input is validated and classified by a deterministic automaton. This is
the other half of the automata story: the Neighbor is a DFA over game events,
and the command line is a DFA over characters and then over tokens.

The reason to build it by hand rather than call the language's regex engine is
parity. Python `re`, `java.util.regex`, and `std::regex` differ in real ways
(Unicode classes, alternation edge cases, backreference support), and
`std::regex` is slow. Three engines would give three behaviours and no
diffable artifact. A hand-written DFA is about 120 lines per language and is
identical by construction.

## Stage 1: character-level lexer

A DFA over ASCII, run with **maximal munch**: from the current offset, keep
consuming while a transition exists, then emit the token ending at the last
accepting offset.

| State | Input | Next |
|-------|-------|------|
| `START` | `a`–`z`, `A`–`Z`, `_` | `WORD` |
| `START` | `0`–`9` | `INT` |
| `START` | space, tab | `START` |
| `START` | end of line | `ACCEPT_END` |
| `START` | anything else | `ERROR` |
| `WORD` | `a`–`z`, `A`–`Z`, `0`–`9`, `_`, `-` | `WORD` |
| `WORD` | space, tab, end of line | accept `WORD`, restart at `START` |
| `WORD` | anything else | `ERROR` |
| `INT` | `0`–`9` | `INT` |
| `INT` | space, tab, end of line | accept `INT`, restart at `START` |
| `INT` | `a`–`z`, `A`–`Z` | `ERROR` |

Tokens carry a `[start, end)` span into the original line. Case is folded to
lowercase for keyword matching, but the original span is preserved so error
messages can quote what the player actually typed.

`ERROR` is a trap state: once entered, the lexer reports the offending offset
and the turn is not consumed.

## Stage 2: token-level grammar DFA

Each command is declared as a fixed sequence of keywords and typed slots in
`data/commands.txt`:

```
help
look
take <item>
go <room>
inventory
use <item> on <target>
craft <craftable>
status
wait
talk <approach>
engage
flee <room>
quit
```

Slot types are `surface`, `item`, `room`, `target`, `craftable`, and
`approach`. Each slot has a fixed vocabulary, also in that file:

```
@surface    door window
@item       couch panels mop knife duct-tape screwdriver spear
@room       apartment laundry roof reception janitor
@target     door window ladder
@craftable  spear
@approach   calm apologize reason threaten
```

Note: `duct tape` (with a space) is accepted as an alias for `duct-tape`; the
parser normalizes it before tokenization so it matches the `item` vocabulary.
`barricade` is likewise accepted as an alias for `panels` when the player takes
the installed window barricade back.

`@target` is the union the `use` command can address: the two surfaces and the
roof ladder. The Neighbor is not a `use` target. `@surface` is reserved for
future surface actions. `@craftable` is the set of recipes `craft` accepts.
Slot words are single `WORD` tokens, so multi-word names are hyphenated
(`duct-tape`).

The declaration compiles to a DFA whose alphabet is `{WORD, INT, END}` plus
the *match outcome* of each slot. Concretely, build a trie over the keyword
sequences, merge it, then determinise by subset construction. Because the
patterns are fixed sequences with no repetition operators, the NFA is a trie
and subset construction collapses it to a small DFA — this is a genuine
regex-to-DFA conversion, just over a restricted language that is worth doing
properly.

If a later command needs optional arguments or repetition (`use <item> (on
<surface>)?`), that is the point where the trie shortcut stops working and the
full Thompson construction (regex → ε-NFA → subset construction → Hopcroft
minimisation) becomes the honest implementation. Keep that as a documented
upgrade path rather than pretending the trie is general.

### Why arguments are recovered by span, not by capture

A DFA has no memory, so it cannot "capture" groups. The standard lexer
technique applies: the DFA accepts the whole token sequence, and argument
values are recovered afterwards from the token spans — the token after `take`
is the item, and so on. Real lexers work exactly this way. Do not try to make
the automaton remember anything.

## Time cost

Only valid time-consuming actions advance the clock. The command set is fixed:
no optional arguments and no repetition. Time is measured in minutes; see
`turn-order.md`.

| Command | Syntax | Time | Player symbol |
|---|---|---|---|
| `help` | `help` | no | — |
| `look` | `look` | no | — |
| `take` | `take <item>` | 3 min | `PLAYER_NOISE` |
| `go` | `go <room>` | 3 min | `PLAYER_NOISE` |
| `inventory` | `inventory` | no | — |
| `use` | `use <item> on <target>` | 3 min | `PLAYER_NOISE` |
| `craft` | `craft <craftable>` | 3 min | `PLAYER_NOISE` |
| `status` | `status` | no | — |
| `wait` | `wait` | 3 min | — (only `TURN_END`) |
| `talk` | `talk <approach>` | 1 min (subdued encounter only) | — |
| `engage` | `engage` | 1 min (hostile encounter only) | — |
| `flee` | `flee <room>` | 2–3 min (encounter only) | — |
| `quit` | `quit` | no | — |

Informational commands (`help`, `look`, `inventory`, `status`) print their own
output and re-prompt. They do not render a frame, so the one-frame-per-turn
rule in `turn-order.md` still holds. `status` prints only the status block —
the `you` / `door` / `window` / `barricades` / `neighbor` / `security` /
`objectives` lines — without the frame header, any other frame content, or a
second prompt. `quit` prints `== goodbye ==` and ends the run.

`talk <approach>` advances the separate dialogue DFA described in `fsm.md`.
The four approaches are `calm`, `apologize`, `reason`, and `threaten`. It is
available only while a won encounter is `subdued`; see the encounter section
below. Each attempt costs 1 minute, even when it stalls or regresses.

## Exploration effects

The exploration `use` pairs are:

| Command | Effect |
|---|---|
| `use couch on door` | Sets the door to `barricaded`, consumes the couch and one barricade resource. The couch may be in the apartment or carried. |
| `use panels on window` | Sets the window to `barricaded`, consumes the panels and one barricade resource. The panels must be carried. |
| `use screwdriver on ladder` | Sets the ladder to `broken`. The screwdriver is a tool and is **not** consumed. |

### Taking installed barricades back

Only the couch and the window barricade can be recovered:

| Command | Effect |
|---|---|
| `take couch` while the door is barricaded | Sets the door back to `open`, carries the couch, and restores one barricade resource. |
| `take barricade` (or `take panels`) while the window is barricaded | Sets the window back to `secured`, carries the panels, and restores one barricade resource. |

Both require the player to be in the apartment and cost 3 minutes like any
other `take`. The screwdriver is a tool and is never installed, so it has no
take-back form.

Crafting is the fourth security objective. `craft spear`:

- requires the mop, kitchen knife, and duct tape in the inventory;
- consumes all three ingredients and adds the spear;
- costs 3 minutes and emits `PLAYER_NOISE`;
- works in any room;
- completes `Objective.SPEAR_BUILT` once, raising the security rating by 1;
- rejects a second spear and never lets the same objective score twice.

The spear is worth `+5` in an engagement, and the existing rule still applies:
only the highest carried item bonus counts.

Recruitment is reachable, so the maximum security rating is 5: door, window,
ladder, spear, and neighbor. The victory threshold remains 3.

## Encounter commands

Entering a common room occupied by the Neighbor starts a **hostile** encounter.
While an encounter is active:

- `engage` (hostile only) rolls a d20 and adds the highest carried item bonus
  (mop +2, spear +5; bonuses never stack). A total of at least 10 wins: the
  Neighbor is subdued, the encounter becomes **subdued**, and the Neighbor stays
  in the room. A total below 10 loses: the player spends 8–10 minutes and is
  returned to the room they entered from.
- `flee <room>` moves the player to an adjacent room, spending 2–3 minutes.
  The Neighbor stays behind. Fleeing a subdued encounter preserves the won
  engagement, so returning to the room resumes the conversation.
- `talk <approach>` (subdued only) steps the dialogue DFA. The correct approach
  advances one disposition, a neutral approach stalls, and `threaten` regresses
  one disposition. Five successful advances recruit the Neighbor, end the
  encounter, and complete `Objective.NEIGHBOR_RECRUITED`.
- Every other gameplay command is rejected with
  `error: deal with the neighbor first`. Informational commands and `quit`
  still work.

Once the Neighbor is recruited, they move into the apartment and remain there
for the rest of the run; entering their former room no longer starts an
encounter. An encounter round costs 1 minute and does not update the Neighbor
DFA.

## Ending

When the countdown reaches zero, the ending check runs. A security rating of at
least 3 is a victory; otherwise it is a defeat. Once the outcome is set,
gameplay commands are rejected with `error: the game is over` without
consuming time, emitting a symbol, or drawing from the PRNG. Informational
commands and `quit` still work.

`GONE` is a DFA terminal state but does not end the run. The countdown
continues and the player may keep exploring.

`seed <int>` and `debug fsm` are not player commands. The seed is set with
`--seed`, and the automaton is dumped with `--dump-fsm`; both are test and
teaching interfaces described in `turn-order.md`.

## Stage 3: the generated artifact

The grammar DFA is compiled **once**, in Python, and committed:

```
python/tools/gen_commands_dfa.py  ->  data/commands.dfa
```

`data/commands.dfa` is a transition table in the same line format as the FSM
files, plus a token-id per accepting state. Java and C++ load it; they do not
compile the grammar themselves.

Two consequences worth stating plainly:

- All three implementations run the *same* automaton, byte for byte, so a
  parity failure in command handling is impossible by construction.
- The artifact is reviewable. A change to `commands.txt` shows up as a diff in
  `data/commands.dfa`, which is a much better review than "trust the parser".

The generator must be deterministic: symbols processed in a fixed sorted
order, subsets enumerated by BFS with a FIFO queue. Otherwise two runs produce
isomorphic DFAs with different state numbering, and the committed artifact
churns on every regeneration.

`data/commands.dfa` is not generated yet; it remains a later parity step.

## Error handling

Every rejection produces one of these, and none of them consume time:

| Situation | Message shape |
|---|---|
| Unknown character | `error: unexpected character '<c>' at column <n>` |
| Incomplete command | `error: <command> needs <what>` |
| Unknown keyword | `error: unknown command '<word>'` |
| Bad slot value | `error: '<value>' is not a valid <slot-type>` |
| Invalid syntax | `error: unexpected '<value>'` |
| Impossible action | `error: <reason>` (for example `error: there is no exit that way`) |
| Empty line | no message, re-prompt |

An impossible action is syntactically valid but cannot be applied to the
current world state — taking an absent item, moving through a missing exit,
barricading an already-barricaded surface, or engaging when no encounter is
active. Like a syntax error it re-prompts and consumes no time.

### Impossible-action messages

| Situation | Message |
|---|---|
| `go` to the same or a non-adjacent room | `error: there is no exit that way` |
| `go` through a barricaded apartment door | `error: the door is blocked` |
| `take` an item that is not in the room | `error: there is no <item> here` |
| `use` from the wrong room | `error: you must be in the apartment` / `error: you must be on the roof` |
| `use` a surface item that is not carried | `error: you do not have the <item>` |
| `use` the couch when it is not present | `error: there is no couch here` |
| `use` an already-barricaded door | `error: the door is already barricaded` |
| `use` an already-barricaded window | `error: the window is already barricaded` |
| `use` the screwdriver on a broken ladder | `error: the ladder is already broken` |
| `use` with no barricade resources | `error: you have no barricade materials` |
| `use` an unsupported item/target pair | `error: that does not work` |
| `craft` without every ingredient | `error: you need a mop, knife, and duct tape` |
| `craft` a spear while already carrying one | `error: you already have a spear` |
| `craft` an unsupported recipe | `error: that does not work` |
| `talk` with no Neighbor in the room | `error: there is no one to talk to` |
| `talk` during a hostile encounter | `error: subdue the neighbor first` |
| `talk` after recruitment | `error: the neighbor is already on your side` |
| `engage` during a subdued encounter | `error: the neighbor is already subdued` |
| any gameplay command during an encounter, except `engage`/`flee`/`talk` | `error: deal with the neighbor first` |
| `engage` outside an encounter | `error: there is no one to engage` |
| `flee` outside an encounter | `error: there is nothing to flee from` |
| `flee` to a non-adjacent room | `error: there is no exit that way` |
| `flee` through a barricaded apartment door | `error: the door is blocked` |
| any gameplay command after the ending check | `error: the game is over` |

Messages contain no addresses, no stack traces, and no internal identifiers.
The proposal's "terminate gracefully" requirement applies to crashes, not to
typos: a typo re-prompts.
