"""Validate the Neighbor controller DFA and optionally dump the expanded table.

    python3 python/tools/validate_fsm.py            # validate
    python3 python/tools/validate_fsm.py --dump     # canonical table, for diffing

Exit code 0 means the data is a total, reachable, deterministic automaton.
Exit code 1 prints every problem found.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python" / "src"))

from tsi.fsm import FsmError, load_machine  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "files",
        nargs="*",
        type=Path,
        default=[ROOT / "data" / "neighbor.fsm", ROOT / "data" / "roll.table"],
        help="transition files (default: data/neighbor.fsm data/roll.table)",
    )
    parser.add_argument("--dump", action="store_true", help="print canonical table")
    args = parser.parse_args(argv)

    try:
        machine = load_machine(args.files)
    except FsmError as exc:
        print(f"invalid: {len(exc.errors)} problem(s)", file=sys.stderr)
        for error in exc.errors:
            print(f"  - {error}", file=sys.stderr)
        return 1

    if args.dump:
        sys.stdout.write(machine.dump())
        return 0

    print(
        f"ok: {len(machine.states)} states, {len(machine.events)} events, "
        f"{len(machine.delta)} transitions, start {machine.start}, "
        f"terminal {', '.join(sorted(machine.terminal))}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
