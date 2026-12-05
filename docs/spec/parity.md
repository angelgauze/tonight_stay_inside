# Cross-language parity contract

`python/`, `java/`, and `cpp/` are three implementations of **the same game**.
Given the same seed and the same command script, all three must produce
byte-identical output, apart from line endings.

This file is the contract that makes that possible. It is not advisory: if a
rule below is broken, `scripts/parity.sh` fails, and the three builds have
silently become three different games.

## Why a contract and not a guideline

Three ports of a game diverge in the same handful of places every time:
number formatting, random number generation, iteration order, newlines, and
locale. None of those are visible in a code review; all of them are visible in
a diff. Writing the rules down once is cheaper than discovering them one at a
time during the demo.

## The rules

| # | Rule | Why it exists |
|---|------|---------------|
| 1 | **No floating point in game logic.** Integers only. | `round()` is half-to-even in Python, `String.format` is half-up in Java, C++ iostreams default to 6 significant digits. Guaranteed divergence. |
| 2 | **No hash-map iteration that affects output.** Iterate arrays, or sort keys first. | Python `dict` is insertion-ordered; `HashMap` and `unordered_map` are not. |
| 3 | **UTF-8 only**, written as explicit bytes. The menu banner in `data/menu_title.txt` is the one non-ASCII output; no emoji and no other locale-dependent characters. | Java's `System.out` uses the platform charset for text, so every language writes UTF-8 bytes through `emit` instead. |
| 4 | **One PRNG, implemented by us** (see below). Never the language's built-in. | "Mersenne Twister" in Python and C++ shares a raw bit stream but not its seeding or range mapping. |
| 5 | **All output goes through one `emit(line)` function** per implementation. | One place to control padding, flushing, and newlines. |
| 6 | **Fixed RNG draw schedule.** The number and order of draws per turn is defined in `turn-order.md`. | An identical PRNG still diverges if one language draws conditionally. |
| 7 | **No locale-sensitive formatting.** Format integers and hex by hand. | `String.format("%d", ...)` under a comma-decimal locale, and similar traps. |
| 8 | **No wall-clock time in output or logic.** The in-game countdown, not timestamps. | Two runs one second apart must match. |
| 9 | **Sound is a side channel.** Sound never prints, consumes randomness, or changes state; only the audio adapter may sleep, and only for the tone's duration. `--dump-sounds` prints a diffable trace. | The harness cannot hear speakers, so it diffs the decision instead. See `sound.md`. |
| 10 | **Prompts and menus are data-driven.** Labels come from `data/prompts.txt` and rows from `data/menu.txt`; `Prompt` writes `<label> > ` with no newline, reads one line, and echoes it only in stream mode. | Every future menu reuses one component, so the echo is byte-identical in all three languages. |
| 11 | **Interactive input and screen clearing are adapters only.** Input is line-based and repaints a single frame; no escape bytes reach scripted output, and both are bypassed entirely for `--script`. | The harness feeds tokens, not keypresses; terminal state must not affect the diff. |

Colour is allowed, but only as hand-written ANSI escape codes gated by
`--no-color`, `NO_COLOR`, non-TTY output, `TERM=dumb`, `--script`,
`--dump-sounds`, and `--dump-fsm`. Golden tests always run with colour
disabled, so colour can never affect parity. See `rendering.md`.

## The PRNG

**SplitMix64.** Ten lines, only 64-bit `+`, `*`, `^`, and `>>`, which behave
identically in all three languages.

| Parameter | Value |
|-----------|-------|
| State | one `uint64`, initialised to `seed` |
| Step | `state += 0x9E3779B97F4A7C15` |
| Mix 1 | `z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9` |
| Mix 2 | `z = (z ^ (z >> 27)) * 0x94D049BB133111EB` |
| Output | `z ^ (z >> 31)` |
| Seed | `uint64`, printed in the game header as 16 lowercase hex digits |

Bounded values use Lemire's multiply-shift on the high 32 bits:

```
below(n) = ((next_u64() >> 32) * n) >> 32      for 1 <= n < 2^31
```

The result is uniform up to a bias of about 2^-32. That bias is irrelevant for
dice, and — the point — it is *the same bias in all three implementations*.
`below(6) + 1` is a d6, and `below(20) + 1` is a d20. Every bounded draw,
including the 2–3 minute flee and 8–10 minute loss ranges, uses `below(n)`, so
each consumes exactly one 64-bit output.

### Language-specific notes

- **Java**: `long` wraps like `uint64_t` and `>>>` is a logical shift, so
  unsigned arithmetic works unchanged. Do not use `Math.floorMod` or
  `Random`. Format hex with `Long.toUnsignedString(v, 16)`, not
  `String.format`, so locale cannot leak in.
- **C++**: use `std::uint64_t` and `ULL` literals. Do not use `<random>`.
- **Python**: mask with `& ((1 << 64) - 1)` after every addition and
  multiplication; Python integers are arbitrary precision.

### The reference vector

SplitMix64 seeded with 0 must produce `e220a8397b1dcdaf` as its first output.
This is a published test vector, not a value blessed from our own code, so it
catches an implementation bug rather than ratifying one.

## Artifacts

| Path | Produced by | Consumed by |
|------|-------------|-------------|
| `tests/parity/rng.seq` | `python/tools/rng_parity.py` | the parity harness, as the reference |
| `tests/parity/sounds_<case>.seq` | Python game, `--dump-sounds` | the parity harness, as the reference |
| `tests/golden/menu_<case>.txt` | Python game, `--script --menu-only` | the parity harness, as the reference |
| `tests/golden/game_<case>.txt` | Python game, `--script` | the Python end-to-end golden test; Java/C++ references once the turn loop is ported |
| `data/prompts.txt`, `data/menu.txt` | hand-written | all three loaders, as menu data |
| `tests/parity/dfa.txt` | `--dump-fsm` (Python; Java/C++ pending) | the parity harness once the ports implement `--dump-fsm`; the Neighbor DFA only |
| `data/commands.dfa` | `python/tools/gen_commands_dfa.py` (later step) | all three command parsers; the command grammar only |

`tests/parity/dfa.txt` and `data/commands.dfa` are separate artifacts for
separate machines: the Neighbor DFA and the command grammar. They must not be
merged or renamed without an approved specification change. The recruitment
dialogue DFA in `data/dialogue.fsm` is a third, independent machine validated by
`python/tools/validate_fsm.py`; it is not part of the Neighbor parity dump.

Menu parity cases pass `--menu-only` so they stop after the selection line.
Java and C++ accept the flag and ignore it until their turn loops exist. Game
goldens use `--script` without `--menu-only` and are currently checked by the
Python test suite only.

**Reference files are only ever regenerated from the Python implementation** —
`rng.seq`, the `sounds_*.seq` traces, and the `menu_*.txt` golden transcripts.
The diff is reviewed before committing. Java and C++ are checked against these
files; they never produce them. Otherwise a bug present in two of three
languages would "agree" and become the reference.

## Running the harness

```
scripts/parity.sh          # build all three, run, diff against the references
scripts/parity.sh --write  # regenerate references from Python (review the diff)

# Java raw input needs the JLine jars on the classpath:
javac -cp 'java/vendor/*' -d /tmp/tsi java/src/tsi/*.java
java -cp '/tmp/tsi:java/vendor/*' tsi.Main
```

The harness normalises `\r\n` to `\n` before diffing, so Windows line endings
are not a parity failure. Parity means "the same lines", not "the same bytes
on disk".

## Checklist when adding a feature

1. Does it consume randomness? If so, add its draws to the schedule in
   `turn-order.md` first, and say exactly when they happen.
2. Does it print anything? Route it through `emit`, using integers and UTF-8
   bytes only.
3. Does it loop over a map? Iterate a sorted list or an array instead.
4. Does it format a number? Hand-format it, or reuse the existing helpers.
5. Add the case to `tests/golden/` and confirm all three implementations pass.
6. If it plays a sound, add a row to `data/sounds.txt`, call `sound(id)` at the
   decision point, and add the case to `tests/parity/sounds_<case>.seq`.
7. If it changes the command grammar, regenerate `data/commands.dfa` and review
   the diff. If it changes the Neighbor automaton, regenerate
   `tests/parity/dfa.txt`.
8. If it changes rendering, update `rendering.md` and regenerate the game
   goldens with `scripts/parity.sh --write`; keep colour out of them.
