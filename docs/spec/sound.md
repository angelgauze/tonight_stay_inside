# Sound: a side channel with a shared contract

Sound is the one deliberate exception to the "no third-party runtime
dependency" rule. It is also the one output the parity harness cannot hear, so
the contract is split in two:

1. **The sound decision** is deterministic and diffed. `sound(id)` appends
   `<id> <freq_hz> <duration_ms>` to a trace, and `--dump-sounds` prints that
   trace. All three languages must agree on it.
2. **The playback** is per-language and is not diffed. Backends may sound
   slightly different; a missing audio device must never change the game.

## The rules

| # | Rule | Why |
|---|------|-----|
| 1 | `sound(id)` never writes to stdout or stderr. | It would corrupt the golden output. |
| 2 | Sound never consumes randomness or changes game state. A playback backend may sleep for the tone's duration, but only in the audio adapter. | Sound must be invisible to the turn pipeline. |
| 3 | Scripted runs (`--script`) never initialise a backend. | The harness runs headless. |
| 4 | Audio initialisation failure is a silent no-op. | No crash, no fallback text, no retry loop. |
| 5 | Frequencies and durations are integers in `data/sounds.txt`. | No floating point in game data or parity traces. |

Rule 1 has one exception: in `--dump-sounds` mode the trace is printed through
`emit`, and game rendering is suppressed. That mode is the test interface, not
gameplay.

## Data format

`data/sounds.txt`, one event per line:

```
# <id> <freq_hz> <duration_ms>
menu_move   880  40
menu_play  1320  90
menu_exit   660 120
menu_error  220 120
```

Durations are milliseconds; frequencies are Hz. Unknown ids are a bug and must
raise at load time or at call time, not be silently dropped.

## Events

| Event | Fired when |
|---|---|
| `menu_move` | selection changes via `up`/`down` |
| `menu_play` | the Play row is selected |
| `menu_exit` | the Exit row is selected, including EOF |
| `menu_error` | an invalid menu key is entered |

Sound is menu-only for now. Adding game-event sounds means adding rows to the
data file and to `docs/spec/menu.md`-style event tables, not new branch logic.

## Backends

| Language | Backend | Dependency |
|---|---|---|
| Python | `pygame.mixer`, 44.1 kHz mono 16-bit PCM | `pip install pygame` in `python/.venv` |
| Java | `javax.sound.sampled.SourceDataLine` | JDK only |
| C++ | `miniaudio`, vendored at `cpp/vendor/miniaudio.h` | header only |

Each backend synthesises a short sine tone from the data-table integers. The
waveform is not part of the parity contract; the trace is.

## Gating

Sound playback is enabled only when all of these hold:

- `--no-sound` was not passed and `NO_SOUND` is not set;
- either `--sound` was passed, **or** the run is interactive (no `--script` and
  stdout is a TTY).

`--no-sound` wins over `--sound`. `--dump-sounds` implies no playback but still
records the trace. Parity harness runs are always non-TTY and pass
`--no-sound` explicitly.
