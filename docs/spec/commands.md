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
status
wait
talk
quit
```

Slot types are `surface`, `item`, `room`, `target`. Each slot has a fixed
vocabulary, also in that file:

```
@surface    door window
@item       couch panels mop knife duct-tape screwdriver spear
@room       apartment laundry roof reception janitor
@target     door window ladder
```

`@target` is the union the `use` command can address: the two surfaces and the
roof ladder. The Neighbor is not a `use` target; interaction with the Neighbor
is the `talk` command. Slot words are single `WORD` tokens, so multi-word names
are hyphenated (`duct-tape`).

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

## Turn cost

Only valid time-consuming actions advance the turn. The command set is fixed:
no optional arguments and no repetition.

| Command | Syntax | Turn | Player symbol |
|---|---|---|---|
| `help` | `help` | no | — |
| `look` | `look` | no | — |
| `take` | `take <item>` | yes | `PLAYER_NOISE` |
| `go` | `go <room>` | yes | `PLAYER_NOISE` |
| `inventory` | `inventory` | no | — |
| `use` | `use <item> on <target>` | yes | `PLAYER_BARRICADE` when the action barricades a surface, otherwise `PLAYER_NOISE` |
| `status` | `status` | no | — |
| `wait` | `wait` | yes | — (only `TURN_END`) |
| `talk` | `talk` | yes | `PLAYER_NOISE` |
| `quit` | `quit` | no | — |

Informational commands (`help`, `look`, `inventory`, `status`) print their own
output and re-prompt. They do not render a frame, so the one-frame-per-turn
rule in `turn-order.md` still holds. `status` prints only the status block —
the `you` / `door` / `window` / `barricades` / `neighbor` lines — without the
frame header, any other frame content, or a second prompt. `quit` prints
`== goodbye ==` and ends the run.

`talk` is declared in the grammar from the start so `data/commands.dfa` stays
stable. In Slice 1 no Neighbor is available, so `talk` is an impossible action:
it re-prompts and consumes no turn. In the full game it is a valid
time-consuming action.

### Phase 4 effects

Only these `use` pairs are implemented in Phase 4:

| Command | Effect |
|---|---|
| `use couch on door` | Sets the door to `barricaded`, consumes the couch and one barricade resource. The couch may be in the apartment or carried. |
| `use panels on window` | Sets the window to `barricaded`, consumes the panels and one barricade resource. The panels must be carried. |
| `use screwdriver on ladder` | Sets the ladder to `broken`. The screwdriver is a tool and is **not** consumed. |

Crafting, combat, encounters, and recruitment are later phases.

Once the DFA reaches `GONE` or `INSIDE`, gameplay commands (`wait`, `go`,
`take`, `use`, `talk`) are rejected with `error: the game is over` without
consuming a turn, emitting a symbol, or drawing from the PRNG. Informational
commands and `quit` still work. The DFA terminal flag is not the game's
victory/defeat verdict; `World.outcome` stays `playing` in Phase 4.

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

## Error handling

Every rejection produces one of these, and none of them consume a turn:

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
barricading an already-barricaded surface, or talking with no Neighbor present.
Like a syntax error it re-prompts and consumes no turn.

### Phase 4 impossible-action messages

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
| `talk` with no Neighbor in the room | `error: there is no one to talk to` |
| `talk` with the Neighbor present in Phase 4 | `error: you cannot talk right now` |
| any gameplay command after a DFA terminal state | `error: the game is over` |

Messages contain no addresses, no stack traces, and no internal identifiers.
The proposal's "terminate gracefully" requirement applies to crashes, not to
typos: a typo re-prompts.
