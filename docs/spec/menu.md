# The main menu

The main menu is the first state of the game. It is deliberately dull: a
prompt-selected, UTF-8 banner plus a two-row list with `Play` and `Exit`.
It exists to establish the input/output pattern that the rest of the game
reuses.

## Formal definition

```
M = (S, Σ, δ, s0, F)

S  = { MENU_MAIN, PLAYING, EXIT }
Σ  = { EMPTY, KEY_<n>, LABEL_<s>, INVALID, EOF }
s0 = MENU_MAIN
F  = { PLAYING, EXIT }
```

`PLAYING` and `EXIT` are terminal for this machine. Selecting a row emits one
sound event (see `docs/spec/sound.md`) and one fixed line. `EXIT` ends the
process. `PLAYING` hands control to the intro and then the turn loop: in an
interactive run the intro is rendered and waits for one ENTER, and in a
scripted run the intro is skipped entirely. `--menu-only` stops after the
selection line, which is how the menu goldens and parity cases stay menu-only.

The menu is data-driven. `data/menu.txt` is the source of truth for the rows;
`data/prompts.txt` supplies the prompt label; `data/menu_title.txt` supplies the
banner. No implementation hard-codes any of them.

## Input alphabet

Interactive runs read **one line per event** from the terminal. The terminal
echoes the typed line, so the program must not echo it again. Scripted runs
read one token per line instead, and the program echoes the token into the
transcript so goldens stay readable.

| Input line | Event |
|---|---|
| `1`, `2`, ... | `KEY_<n>` — select that row if the key exists |
| a row label, e.g. `play`, `exit` | `LABEL_<s>` — select that row, case-insensitive |
| empty line, `enter` | `EMPTY` — show the prompt again, silently |
| any other line | `INVALID` — play `menu_error`, print an error, re-render |
| Ctrl-C, Ctrl-D, end of file | `EOF` — behave like selecting `Exit` |

A line is trimmed before matching. Keys and labels are both accepted, so `1`
and `play` select the same row. There is no cursor and no arrow-key
navigation; the prompt is the only input surface.

Line input needs no terminal backend, and scripted runs never initialise one.

## The reusable prompt

`Prompt` is a small component shared by every future menu. It takes a `write`
callback that emits text fragments and a `read` callback that returns one
event token. Its contract is:

1. Write `<label> > ` with **no trailing newline**, then flush.
2. Read one line.
3. In stream mode (scripts and piped stdin), echo the token on that same line
   and write a newline. In an interactive TTY the terminal has already echoed
   the line, so write nothing; on `EOF`, write a newline so the closing line
   starts cleanly. `EMPTY` has no visible characters.

Labels come from `data/prompts.txt`, one per line:

```
# <menu-id> <label, may contain spaces>
main choose option
intro press enter to begin
game command
```

The menu id is the first whitespace-delimited token; the rest of the line is
the label verbatim. Later menus pass their own labels (for example
`inventory 3`) to the same component without changing it.

## Rendering

Every menu render emits the lines of `data/menu_title.txt` first, verbatim,
through the implementation's `emit`. The file is UTF-8 with LF endings;
loaders replace U+00A0 with an ordinary space and trim trailing whitespace, but
keep leading spaces and the block characters. In stream mode (scripts and
`--dump-sounds`) it is intentionally reprinted on **every** render, including
after an invalid choice.

When colour is enabled, the banner uses the `title` role, rows use `heading`,
the prompt uses `prompt`, and menu errors use `error`. Colour is gated exactly
as in `rendering.md`; it never reaches scripted output.

After the title, each render emits one line per row:

```
1 Play
2 Exit
```

There is no cursor or selection marker. The prompt is **not** part of
`render()` — it is written by `Prompt` with no newline, so typed input lands
after `> `. All output still goes through the same UTF-8 writer and is flushed
immediately, so the menu appears before any input is read.

### Screen presentation

Interactive TTY runs paint a single frame instead of appending a new one. The
implementation passes `Menu` a `clear` callback; before each frame it writes
`ESC [ H` (home) followed by `ESC [ J` (erase to the end of the screen), so the
previous banner and rows are replaced and only one menu is visible. Scrollback
above the frame is left intact. The callback is installed only when both stdin
and stdout are TTYs and the run is neither `--script` nor `--dump-sounds`.

Clearing is presentation-only: the logical render is unchanged, scripted output
never contains escape bytes, and the golden transcripts and parity traces are
unaffected. On Windows the callback is enabled only when VT processing can be
turned on; otherwise the menu falls back to the stream behaviour.

In screen mode the invalid-choice line is painted as the last line of the fresh
frame rather than printed before it, and an empty Enter repaints the frame so
stray prompt lines do not accumulate. Stream mode keeps the rules below.

After a selection, one fixed line is emitted for the selection itself:

| Action | Line |
|---|---|
| `play` | `== starting game ==` |
| `exit` | `== goodbye ==` |

`exit` ends the process. `play` continues into the intro and then the game
loop; the intro is described under "Intro rendering" below.

In stream mode an invalid choice emits `error: invalid menu choice` before the
fresh render; in screen mode it is the last line of that render. An empty Enter
emits no error in either mode.

### Intro rendering

In an interactive run, `play` renders `data/intro.txt` and then waits for one
ENTER. Each loaded line of `data/intro.txt` is printed as its own
newline-terminated line, in file order. Comment lines (`# …`) are skipped and
blank lines separate paragraphs. After the last line, the `intro` label from
`data/prompts.txt` is written with no trailing newline, and the run reads
exactly one ENTER.

Scripted runs suppress the intro entirely (see "Scripted runs" below), so no
ENTER token is consumed from the script.

## Scripted runs

`--script <file>` feeds the file instead of the terminal. A script is one event
per line, e.g.:

```
play
status
quit
```

Scripted runs never initialise an audio or terminal backend. Without
`--menu-only`, the menu is followed by the turn loop and the same script feeds
both. `--menu-only` stops after the selection line, which is how the menu
goldens and parity harness isolate the menu. `--dump-sounds` runs the script
with game rendering suppressed and prints the sound-event trace instead
(`docs/spec/sound.md`); it never enters the turn loop. Scripted runs also
suppress the intro, so no ENTER token is consumed from the script.
