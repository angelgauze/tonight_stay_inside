"""Entry point for the Python build of Tonight, Stay Inside.

The menu selects Play or Exit. Play renders the intro on a terminal and then
runs the turn loop; scripted runs skip the intro. See docs/spec/menu.md,
docs/spec/turn-order.md, and docs/spec/rendering.md.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Running this file directly puts python/src/tsi on sys.path, not python/src.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tsi.engine import Engine  # noqa: E402
from tsi.game import Game  # noqa: E402
from tsi.menu import Menu, Reader  # noqa: E402
from tsi.prompt import load_prompts  # noqa: E402
from tsi.screen import make_clear  # noqa: E402
from tsi.sound import Sound  # noqa: E402
from tsi.intro import render_intro  # noqa: E402
from tsi.style import Styler, color_enabled  # noqa: E402

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[3] / "data"
DEFAULT_SEED = 42


def hex_seed(value: str) -> int:
    try:
        seed = int(value, 16)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("seed must be hexadecimal") from exc
    if seed < 0:
        raise argparse.ArgumentTypeError("seed must be non-negative")
    return seed


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Tonight, Stay Inside")
    parser.add_argument(
        "--seed",
        metavar="HEX",
        type=hex_seed,
        default=DEFAULT_SEED,
        help="PRNG seed (default: 2a)",
    )
    parser.add_argument("--script", metavar="FILE", help="read events from a file")
    parser.add_argument(
        "--menu-only",
        action="store_true",
        help="run the menu and stop (used by menu parity cases)",
    )
    parser.add_argument("--no-color", action="store_true", help="disable ANSI colour")
    parser.add_argument("--sound", action="store_true", help="force menu audio on")
    parser.add_argument("--no-sound", action="store_true", help="disable menu audio")
    parser.add_argument(
        "--dump-sounds", action="store_true", help="print the sound trace and exit"
    )
    parser.add_argument(
        "--dump-fsm", action="store_true", help="dump the transition table and exit"
    )
    parser.add_argument("--data-dir", metavar="DIR", help="directory holding data files")
    return parser.parse_args(argv)


def sound_enabled(args: argparse.Namespace) -> bool:
    if args.no_sound:
        return False
    if args.sound:
        return True
    if args.script is not None:
        return False
    return sys.stdout.isatty() and "NO_SOUND" not in os.environ


def make_reader(script: str | None) -> Reader:
    if script is not None:
        lines = Path(script).read_text(encoding="ascii").splitlines()
        pending = list(lines)

        def read_script() -> str | None:
            if not pending:
                return None
            return pending.pop(0)

        return read_script

    def read_stdin() -> str | None:
        try:
            line = sys.stdin.readline()
        except KeyboardInterrupt:
            return None
        if line == "":
            return None
        return line.rstrip("\n").rstrip("\r")

    return read_stdin


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    data_dir = Path(args.data_dir) if args.data_dir else DEFAULT_DATA_DIR
    if args.dump_fsm:
        from tsi.fsm import load_default as load_machine

        sys.stdout.buffer.write(load_machine(data_dir).dump().encode("utf-8"))
        sys.stdout.buffer.flush()
        return 0

    sound = Sound.load(data_dir / "sounds.txt", sound_enabled(args))

    def write(text: str) -> None:
        # Explicit UTF-8 bytes: the banner is not ASCII and stdout's locale
        # encoding must not affect the parity diff. Prompts need an unflushed
        # partial line, so this writes fragments rather than whole lines.
        sys.stdout.buffer.write(text.encode("utf-8"))
        sys.stdout.buffer.flush()

    def emit(line: str) -> None:
        write(line + "\n")

    def silent(text: str) -> None:
        return None

    game_write = silent if args.dump_sounds else write
    clear = None
    if args.script is None and not args.dump_sounds:
        clear = make_clear(game_write)
    # An interactive terminal echoes the line; scripts and pipes do not.
    echo = args.script is not None or not sys.stdin.isatty()
    styler = Styler(
        color_enabled(
            no_color=args.no_color,
            script=args.script,
            dump_sounds=args.dump_sounds,
            dump_fsm=args.dump_fsm,
        )
    )
    read = make_reader(args.script)
    menu = Menu.load(
        data_dir / "menu.txt",
        game_write,
        sound,
        clear=clear,
        echo=echo,
        styler=styler,
    )
    action = menu.run(read)
    if action == "play" and not args.menu_only and not args.dump_sounds:
        if args.script is None:
            # Interactive runs render the intro and wait for one ENTER.
            render_intro(
                game_write, read, data_dir, echo=echo, styler=styler
            )
        prompts = load_prompts(data_dir / "prompts.txt")
        if "game" not in prompts:
            raise ValueError("missing prompt id: game")
        engine = Engine.from_default(data_dir, seed=args.seed)
        Game(
            engine,
            read,
            game_write,
            prompts["game"],
            styler=styler,
            clear=clear,
            echo=echo,
        ).run()
    if args.dump_sounds:
        sound.dump(emit)
    sys.stdout.buffer.flush()
    return 0 if action in ("play", "exit") else 1


if __name__ == "__main__":
    raise SystemExit(main())
