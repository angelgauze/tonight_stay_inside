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
barricade <surface>
use <item> on <surface>
go <direction>
seed <int>
status
help
quit
debug fsm
```

Slot types are `surface`, `item`, `direction`, `int`. Each slot has a fixed
vocabulary, also in that file:

```
@surface    door window
@direction  north south east west
@item       chair table lamp
```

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
values are recovered afterwards from the token spans — the token after
`barricade` is the surface, and so on. Real lexers work exactly this way.
Do not try to make the automaton remember anything.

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
| Empty line | no message, re-prompt |

Messages contain no addresses, no stack traces, and no internal identifiers.
The proposal's "terminate gracefully" requirement applies to crashes, not to
typos: a typo re-prompts.
