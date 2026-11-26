"""Emit the canonical RNG parity sequence.

The output is committed as tests/parity/rng.seq. `java/` and `cpp/` must
reproduce it byte for byte. See docs/spec/parity.md for the format and for why
only this implementation may regenerate it.

    python3 python/tools/rng_parity.py > tests/parity/rng.seq
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tsi.rng import Rng, hex16  # noqa: E402

# Seeds chosen to cover: the all-zero state, the identity case, a small
# value, and one with the top bit set (exercises unsigned handling).
SEEDS: tuple[int, ...] = (0x0, 0x1, 0x2A, 0xDEADBEEFCAFEBABE)

U64_PER_SEED = 8

# (range, count). 6 and 100 are not powers of two, so the multiply-shift
# mapping is exercised rather than a shift. 1 is the degenerate case.
RANGES: tuple[tuple[int, int], ...] = ((6, 20), (100, 20), (1, 3))


def main() -> None:
    out: list[str] = []
    for seed in SEEDS:
        rng = Rng(seed)
        out.append(f"seed {hex16(seed)}")
        for _ in range(U64_PER_SEED):
            out.append(f"u64 {hex16(rng.next_u64())}")
        for n, count in RANGES:
            for _ in range(count):
                out.append(f"below {n} {rng.below(n)}")
    sys.stdout.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
