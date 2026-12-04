"""SplitMix64 PRNG.

Reference implementation. `java/src/tsi/Rng.java` and `cpp/src/rng.hpp` must
produce byte-identical output for the same seed; see docs/spec/parity.md.

Do not replace this with `random.Random`. Python's Mersenne Twister shares a
raw bit stream with C++'s `std::mt19937`, but not its seeding or its range
mapping, so the two languages would produce different games from the same
seed.
"""

from __future__ import annotations

MASK64 = (1 << 64) - 1

GAMMA = 0x9E3779B97F4A7C15
MIX1 = 0xBF58476D1CE4E5B9
MIX2 = 0x94D049BB133111EB

# `below(n)` uses the high 32 bits as a multiplier, which requires n to fit in
# 31 bits so the product stays inside 64 bits. Trivially true for dice.
MAX_BELOW = 1 << 31


class Rng:
    """Deterministic SplitMix64 stream."""

    __slots__ = ("_state",)

    def __init__(self, seed: int) -> None:
        if seed < 0:
            raise ValueError("seed must be non-negative")
        self._state = seed & MASK64

    def next_u64(self) -> int:
        """Advance the stream and return the next 64-bit value."""
        self._state = (self._state + GAMMA) & MASK64
        z = self._state
        z = ((z ^ (z >> 30)) * MIX1) & MASK64
        z = ((z ^ (z >> 27)) * MIX2) & MASK64
        return z ^ (z >> 31)

    def below(self, n: int) -> int:
        """Return a value in [0, n). Consumes exactly one 64-bit draw."""
        if not 1 <= n < MAX_BELOW:
            raise ValueError(f"below(n) requires 1 <= n < 2**31, got {n}")
        return ((self.next_u64() >> 32) * n) >> 32

    def d6(self) -> int:
        """Return a value in [1, 6]. Consumes exactly one 64-bit draw."""
        return self.below(6) + 1

    def d20(self) -> int:
        """Return a value in [1, 20]. Consumes exactly one 64-bit draw."""
        return self.below(20) + 1


def hex16(value: int) -> str:
    """Format as 16 lowercase hex digits. Locale-independent by construction."""
    return f"{value & MASK64:016x}"
