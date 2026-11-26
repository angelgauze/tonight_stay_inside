# Tonight, Stay Inside

An open-source console game where you try to keep something *out* of your
apartment. An autonomous Neighbor tries to get in, driven by a deterministic
finite automaton; your typed commands are validated by a second automaton.

Built for CS205-2, Automata Theory and Formal Languages — Clem Studios.

The point of the repository is that the game is small enough to read. If you
want to understand how a DFA turns into enemy behaviour, start at
`data/neighbor.fsm` and follow `docs/spec/fsm.md`.

## Status

| Piece | State |
|---|---|
| Specs (`docs/spec/`) | written |
| Neighbor DFA (`data/`) | draft table, validated as total + reachable |
| SplitMix64 PRNG, all three languages | done, parity verified |
| Cross-language parity harness | done |
| Python reference game | not started |
| Java port | PRNG only |
| C++ port | PRNG only |
| Command lexer (DFA) | specced, not built |
| Golden transcripts | not started |

## Layout

```
docs/spec/        parity.md  fsm.md  commands.md  turn-order.md
data/             neighbor.fsm  roll.table
python/           src/tsi/{rng,fsm}.py   tools/   tests/
java/             src/tsi/{Rng,RngParity}.java
cpp/              src/{rng.hpp,rng.cpp,rng_parity.cpp}   CMakeLists.txt
scripts/          parity.sh
tests/parity/     rng.seq        committed reference output
```

## Requirements

- Python 3.11+
- JDK 21+ (`javac`, `java`)
- A C++20 compiler (`g++` or `clang++`), CMake 3.20+ if you use it

No third-party runtime dependencies in any language. That is deliberate; see
the reasoning in `docs/spec/parity.md`.

## Running

Validate the automaton:

```
python3 python/tools/validate_fsm.py
```

Run the Python tests:

```
cd python
python3 -m venv .venv
.venv/bin/pip install pytest
.venv/bin/python -m pytest
```

`python/pyproject.toml` holds tool configuration only (pytest paths, ruff,
mypy); it is not a distributable package. pytest is the only third-party
dependency anywhere, and it is a dev dependency — no game code imports it.

Check that all three languages agree:

```
scripts/parity.sh
```

## Why three languages

The course requires the same game in Python, Java, and C++. Rather than write
three games, the project is written against a **parity contract**: identical
output for identical input, verified by a harness rather than by hope.

That contract is the interesting engineering here. It forces a few decisions
that a single-language project never has to make:

- the PRNG is implemented by hand, because the three standard libraries
  disagree about seeding and range mapping;
- the automaton is a **data table** rather than three class hierarchies, so
  there is one machine and three loaders;
- guards like "is the door barricaded" are encoded as input symbols, because a
  DFA has no predicates and no memory;
- no floating point, no locale formatting, no hash-map iteration, no
  timestamps in output.

Each of those is documented where it is enforced.

## Documentation

| File | Contents |
|---|---|
| `docs/spec/parity.md` | The cross-language contract, the PRNG spec, the harness |
| `docs/spec/fsm.md` | The Neighbor automaton, formally, and the rules that keep it a DFA |
| `docs/spec/commands.md` | The command lexer and grammar automaton |
| `docs/spec/turn-order.md` | Turn pipeline, RNG draw schedule, rendering, `debug fsm` |

## Limitations

- The transition table is a **draft**: total and reachable, but not balanced or
  playtested.
- Desktop only. Keyboard only. ASCII only.
- Windows line endings are normalised by the harness rather than fought at the
  source.
