# The main menu

The main menu is the first state of the game. It is deliberately dull: a
keyboard-selected, UTF-8 banner plus a two-row list with `Play` and `Exit`.
It exists to establish the input/output pattern the rest of the game will use
before the turn loop is written.

## Formal definition

```
M = (S, Σ, δ, s0, F)

S  = { MENU_MAIN, PLAYING, EXIT }
Σ  = { UP, DOWN, EMPTY, KEY_<n>, INVALID, EOF }
s0 = MENU_MAIN
F  = { PLAYING, EXIT }
```

`PLAYING` and `EXIT` are terminal for this machine. Selecting a row emits one
sound event (see `docs/spec/sound.md`) and one fixed line, then the process
ends. Until the turn loop exists, `PLAYING` is represented by the line
`== starting game ==`; that hook is replaced by the real game in the next step.

The menu is data-driven. `data/menu.txt` is the source of truth for the rows;
`data/prompts.txt` supplies the prompt label; `data/menu_title.txt` supplies the
banner. No implementation hard-codes any of them.

## Input alphabet

Interactive runs read **single keypresses** in raw mode. Arrow key escape
sequences are decoded into `up` / `down` before they can be echoed as `^[[A`
text, and the terminal is always restored after each read. Scripted runs read
one token per line instead, so goldens stay readable.

| Keypress / script token | Event |
|---|---|
| `1`, `2`, ... | `KEY_<n>` — select that row if the key exists |
| Up arrow, `up`, `ESC [ A` | `UP` — move the marker up, wrapping |
| Down arrow, `down`, `ESC [ B` | `DOWN` — move the marker down, wrapping |
| Enter on an empty line, `enter` | `EMPTY` — show the prompt again, silently |
| any other key | `INVALID` — play `menu_error`, print an error, re-render |
| Ctrl-C, Ctrl-D, end of file | `EOF` — behave like selecting `Exit` |

Enter does not select the highlighted row. The `>>` marker shows which row an
arrow move last reached; selection is still by number. This keeps `EMPTY`
side-effect-free and makes the same token stream work in scripts and in a TTY.

Raw input dependencies: Python uses `termios` (POSIX) or `msvcrt` (Windows),
C++ uses `termios` or `_getch`, and Java uses vendored JLine 3 jars in
`java/vendor/`. Scripted runs never load a terminal backend.

## The reusable prompt

`Prompt` is a small component shared by every future menu. It takes a `write`
callback that emits text fragments and a `read` callback that returns one
event token. Its contract is:

1. Write `<label> > ` with **no trailing newline**, then flush.
2. Read one event.
3. Echo the token on that same line and write a newline. `UP`, `DOWN`,
   `EMPTY`, and `EOF` have no visible characters, so they echo nothing.

Labels come from `data/prompts.txt`, one per line:

```
# <menu-id> <label, may contain spaces>
main choose option
```

The menu id is the first whitespace-delimited token; the rest of the line is
the label verbatim. Later menus pass their own labels (for example
`inventory 3`) to the same component without changing it.

## Rendering

Every menu render emits the lines of `data/menu_title.txt` first, verbatim,
through the implementation's `emit`. The file is UTF-8 with LF endings;
loaders replace U+00A0 with an ordinary space and trim trailing whitespace, but
keep leading spaces and the block characters. It is intentionally reprinted on
**every** render, including after a move or an invalid key.

After the title, each render emits one line per row:

```
>> 1 Play
   2 Exit
```

The selected row is prefixed with `>> `; every other row is prefixed with three
spaces. The prompt is **not** part of `render()` — it is written by `Prompt`
with no newline, so typed input lands after `> `. All output still goes through
the same UTF-8 writer and is flushed immediately, so the menu appears before
any input is read.

After a selection, exactly one more line is emitted:

| Action | Line |
|---|---|
| `play` | `== starting game ==` |
| `exit` | `== goodbye ==` |

An invalid key emits `error: invalid menu key` before the fresh render. An
empty Enter emits no error.

## Scripted runs

`--script <file>` feeds the file instead of the terminal. A script is one event
per line, e.g.:

```
down
```

Scripted runs never initialise an audio or terminal backend. `--dump-sounds`
runs the same script with game rendering suppressed and prints the sound-event
trace instead (`docs/spec/sound.md`); this is what the parity harness diffs.
