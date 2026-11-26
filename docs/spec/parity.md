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
| 3 | **ASCII only** in all output: no box-drawing characters, no emoji. | Java's `System.out` uses the platform charset; Windows consoles vary. |
| 4 | **One PRNG, implemented by us** (see below). Never the language's built-in. | "Mersenne Twister" in Python and C++ shares a raw bit stream but not its seeding or range mapping. |
| 5 | **All output goes through one `emit(line)` function** per implementation. | One place to control padding, flushing, and newlines. |
| 6 | **Fixed RNG draw schedule.** The number and order of draws per turn is defined in `turn-order.md`. | An identical PRNG still diverges if one language draws conditionally. |
| 7 | **No locale-sensitive formatting.** Format integers and hex by hand. | `String.format("%d", ...)` under a comma-decimal locale, and similar traps. |
| 8 | **No wall-clock time in output or logic.** Turn counter, not timestamps. | Two runs one second apart must match. |

Colour is allowed, but only as hand-written ANSI escape codes gated by
`--no-color` (and the `NO_COLOR` environment variable). Golden tests always run
with colour disabled, so colour can never affect parity.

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
`below(6) + 1` is a d6.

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
| `tests/parity/dfa.txt` | Python DFA generator (later step) | the parity harness |

**`rng.seq` is only ever regenerated from the Python implementation**, and the
diff is reviewed before committing. Java and C++ are checked against it; they
never produce it. Otherwise a bug present in two of three languages would
"agree" and become the reference.

## Running the harness

```
scripts/parity.sh          # build all three, run, diff against rng.seq
scripts/parity.sh --write  # regenerate rng.seq from Python (review the diff)
```

The harness normalises `\r\n` to `\n` before diffing, so Windows line endings
are not a parity failure. Parity means "the same lines", not "the same bytes
on disk".

## Checklist when adding a feature

1. Does it consume randomness? If so, add its draws to the schedule in
   `turn-order.md` first, and say exactly when they happen.
2. Does it print anything? Route it through `emit`, using only integers and
   ASCII.
3. Does it loop over a map? Iterate a sorted list or an array instead.
4. Does it format a number? Hand-format it, or reuse the existing helpers.
5. Add the case to `tests/golden/` and confirm all three implementations pass.
