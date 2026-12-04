"""Tests for the SplitMix64 implementation.

The first test is the important one: it checks against a published test vector
rather than against our own output, so it can catch a wrong implementation
instead of blessing it.
"""

from __future__ import annotations

import pytest

from tsi.rng import MAX_BELOW, MASK64, Rng, hex16


def test_matches_published_splitmix64_vector() -> None:
    # SplitMix64 seeded with 0 has this well-known first output.
    assert Rng(0).next_u64() == 0xE220A8397B1DCDAF


def test_hex16_formats_lowercase_zero_padded() -> None:
    assert hex16(0) == "0000000000000000"
    assert hex16(1) == "0000000000000001"
    assert hex16(0xDEADBEEFCAFEBABE) == "deadbeefcafebabe"
    assert len(hex16(MASK64)) == 16


def test_same_seed_same_stream() -> None:
    a, b = Rng(42), Rng(42)
    assert [a.next_u64() for _ in range(100)] == [b.next_u64() for _ in range(100)]


def test_different_seeds_diverge() -> None:
    a, b = Rng(1), Rng(2)
    assert a.next_u64() != b.next_u64()


@pytest.mark.parametrize("n", [1, 2, 6, 100, 1000])
def test_below_stays_in_range(n: int) -> None:
    rng = Rng(7)
    values = [rng.below(n) for _ in range(2000)]
    assert all(0 <= v < n for v in values)


def test_below_consumes_exactly_one_draw() -> None:
    seed, n = 1234, 6
    expected = ((Rng(seed).next_u64() >> 32) * n) >> 32
    assert Rng(seed).below(n) == expected


def test_below_rejects_out_of_range() -> None:
    rng = Rng(0)
    for bad in (0, -1, MAX_BELOW, MAX_BELOW + 1):
        with pytest.raises(ValueError):
            rng.below(bad)


def test_d6_covers_one_to_six() -> None:
    rng = Rng(99)
    seen = {rng.d6() for _ in range(2000)}
    assert seen == {1, 2, 3, 4, 5, 6}


def test_d20_covers_one_to_twenty() -> None:
    rng = Rng(99)
    seen = {rng.d20() for _ in range(5000)}
    assert seen == set(range(1, 21))


def test_seed_is_masked_to_64_bits() -> None:
    assert Rng(MASK64 + 1).next_u64() == Rng(0).next_u64()
