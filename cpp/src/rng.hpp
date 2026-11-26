// SplitMix64 PRNG.
//
// Must stay byte-identical to python/src/tsi/rng.py and java/src/tsi/Rng.java.
// See docs/spec/parity.md.
//
// Do not replace this with <random>. std::mt19937 and Python's Mersenne
// Twister share a raw bit stream but not their seeding or range mapping, so
// "identical playthroughs" would become impossible.

#pragma once

#include <cstdint>
#include <stdexcept>
#include <string>

namespace tsi {

class Rng {
public:
    explicit Rng(std::uint64_t seed) : state_(seed) {}

    // Advance the stream and return the next 64-bit value.
    std::uint64_t next_u64() {
        state_ += 0x9E3779B97F4A7C15ULL;
        std::uint64_t z = state_;
        z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
        z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
        return z ^ (z >> 31);
    }

    // Return a value in [0, n). Consumes exactly one 64-bit draw.
    //
    // The multiply-shift keeps the high 32 bits of the draw, so n must stay
    // below 2^31 to match the other implementations' documented range.
    std::uint32_t below(std::uint32_t n) {
        if (n == 0) {
            throw std::invalid_argument("below(n) requires n >= 1");
        }
        if (n >= 0x80000000u) {
            throw std::invalid_argument("below(n) requires n < 2**31");
        }
        return static_cast<std::uint32_t>(((next_u64() >> 32) * n) >> 32);
    }

    // Return a value in [1, 6]. Consumes exactly one 64-bit draw.
    int d6() { return static_cast<int>(below(6)) + 1; }

private:
    std::uint64_t state_;
};

// Format as 16 lowercase hex digits, zero padded.
std::string hex16(std::uint64_t value);

}  // namespace tsi
