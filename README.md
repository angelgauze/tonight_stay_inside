# Tonight, Stay Inside

An open-source console game where you barricade your apartment before a
mysterious entity arrives. An autonomous Neighbor roams the building, driven by
a deterministic finite automaton; your typed commands are validated by a second
automaton. The Neighbor and the entity from the emergency broadcast are the same
character.

Built for CS205-2, Automata Theory and Formal Languages — Clem Studios.

The point of the repository is that the game is small enough to read. If you
want to understand how a DFA turns into enemy behaviour, start at
`data/neighbor.fsm` and follow `docs/spec/fsm.md`.

## Status

| Piece | State |
|---|---|
| Specs (`docs/spec/`) | written |
| Neighbor DFA (`data/`) | draft table, 6 states / 8 events / 48 transitions, validated as total + reachable |
| SplitMix64 PRNG, all three languages | done, parity verified |
| Cross-language parity harness | exists; currently red because the Java/C++ menus are pre-revert and the Java jars are absent |
| Main menu | Python prompt-driven; Java/C++ still arrow-based (port pending) |
| Reusable prompt | done, label from `data/prompts.txt` |
| Menu sounds | Python done; Java/C++ pending port |
| Python reference game | playable: menu, intro, turn loop, renderer, encounters, endings, colour |
| Java port | PRNG + menu |
| C++ port | PRNG + menu |
| Command lexer (DFA) | done (Python) |
| Game engine (Phase 6) | minutes countdown, occupied-room encounters, d20 checks, ending policy, spear crafting, and five-talk recruitment via a separate dialogue DFA |
| `--dump-fsm` | Python done; `tests/parity/dfa.txt` committed |
| Golden transcripts | menu cases and full-game victory/defeat cases committed |
| Phase 0 game contract | implemented in Python; Java/C++ ports pending |

## Layout

```
docs/spec/        parity.md  fsm.md  commands.md  turn-order.md  rendering.md  menu.md  sound.md
data/             commands.txt  neighbor.fsm  dialogue.fsm  roll.table  menu.txt  menu_title.txt  prompts.txt  sounds.txt  intro.txt
python/           src/tsi/{rng,fsm,commands,world,engine,style,render,game,menu,prompt,screen,sound,intro,main}.py   tools/   tests/
java/             src/tsi/{Rng,RngParity,Menu,Prompt,Sound,Main}.java  vendor/README.md
cpp/              src/{rng,menu,prompt,sound}.*  src/main.cpp  vendor/miniaudio.h  CMakeLists.txt
scripts/          parity.sh
tests/parity/     rng.seq  dfa.txt  sounds_*.seq   committed reference output
tests/golden/     menu_*.script  menu_*.txt  game_*.script  game_*.txt   committed transcripts
```

## Requirements

- Python 3.11+
- JDK 21+ (`javac`, `java`)
- A C++20 compiler (`g++` or `clang++`), CMake 3.20+ if you use it
- Optional: `pygame` for Python menu audio (`pip install pygame` in `.venv`)
- Java raw keyboard input needs JLine 3 jars in `java/vendor/`; they are not committed (`.gitignore` excludes `*.jar`), so add them before building Java

There are no third-party dependencies in game logic: that is deliberate; see
`docs/spec/parity.md`. The exceptions are audio playback — Python uses `pygame`,
Java uses the JDK's `javax.sound.sampled`, and C++ uses the vendored
`cpp/vendor/miniaudio.h` — and Java terminal input, which uses JLine. Both are
adapters: audio is a side channel disabled in scripted and parity runs
(`docs/spec/sound.md`), and terminal adapters are bypassed by `--script`.

## Running

Validate the automaton:

```
python3 python/tools/validate_fsm.py
```

Run the Python tests:

```
cd python
python3 -m venv .venv
.venv/bin/pip install pytest pygame
.venv/bin/python -m pytest
```

`pygame` is optional: without it, menu sounds silently do nothing. Game
logic never imports it. `python/pyproject.toml` holds tool configuration only
(pytest paths, ruff, mypy); it is not a distributable package.

Run the menu interactively in any language (add `--sound` to force audio on,
or `--no-sound` to force it off):

```
python3 python/src/tsi/main.py
javac -cp 'java/vendor/*' -d /tmp/tsi java/src/tsi/*.java && java -cp '/tmp/tsi:java/vendor/*' tsi.Main
cmake -S cpp -B cpp/build && cmake --build cpp/build && ./cpp/build/tsi_game
```

The Java command needs the JLine jars in `java/vendor/` first; they are not
committed. Only the Python build reaches the turn loop today; Java and C++ are
still menu-only.

Run a scripted full game:

```
python3 python/src/tsi/main.py --script tests/golden/game_victory.script --no-sound
```

Run only the menu (the menu goldens and parity cases use this):

```
python3 python/src/tsi/main.py --script tests/golden/menu_play.script --no-sound --menu-only
```

Run a scripted menu session with the sound trace:

```
python3 python/src/tsi/main.py --script tests/golden/menu_play.script --dump-sounds --no-sound
```

Check that all three languages agree on the shared menu and RNG surfaces:

```
scripts/parity.sh
```

Regenerate the Python references after an intentional change:

```
scripts/parity.sh --write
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
| `docs/spec/fsm.md` | The Neighbor automaton and the separate dialogue DFA, formally |
| `docs/spec/commands.md` | The command lexer and grammar automaton |
| `docs/spec/turn-order.md` | Turn pipeline, RNG draw schedule, rendering, `--dump-fsm` |
| `docs/spec/rendering.md` | Frame layout, map, status, effects, encounter panel, colour, script flags |
| `docs/spec/menu.md` | The main menu state, prompt component, line input, and scripted input |
| `docs/spec/sound.md` | Menu sound events, data format, and backend rules |

## Limitations

- The transition table is a **draft**: total and reachable, but not balanced or
  playtested.
- Recruiting the Neighbor is implemented: win an engagement, then make five
  successful `talk <approach>` advances. The dialogue is a separate DFA, so the
  Neighbor controller table is unchanged. Crafting the spear is implemented.
- Only the Python build has the turn loop; Java and C++ are menu-only until
  they are ported.
- Desktop only. Keyboard only. UTF-8 output; the menu banner uses block characters and needs a UTF-8 terminal. Scripted runs are silent.
- The banner is 146 columns wide and will wrap in narrow terminals.
- Enter on an empty line only re-shows the prompt; type a row's number or label. See `docs/spec/menu.md`.
- Windows line endings are normalised by the harness rather than fought at the
  source.
