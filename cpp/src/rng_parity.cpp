// Emit the canonical RNG parity sequence.
//
// Must match tests/parity/rng.seq exactly. See docs/spec/parity.md.

#include <cstdint>
#include <iostream>
#include <iterator>
#include <string>

#include "rng.hpp"

namespace {

// Seeds chosen to cover: the all-zero state, the identity case, a small
// value, and one with the top bit set (exercises unsigned handling).
constexpr std::uint64_t kSeeds[] = {
    0x0ULL, 0x1ULL, 0x2AULL, 0xDEADBEEFCAFEBABEULL
};

constexpr int kU64PerSeed = 8;

constexpr std::uint32_t kRangeN[] = {6, 100, 1};
constexpr int kRangeCount[] = {20, 20, 3};

}  // namespace

int main() {
    std::string out;
    out.reserve(4096);

    for (std::uint64_t seed : kSeeds) {
        tsi::Rng rng(seed);
        out += "seed " + tsi::hex16(seed) + "\n";

        for (int i = 0; i < kU64PerSeed; ++i) {
            out += "u64 " + tsi::hex16(rng.next_u64()) + "\n";
        }

        for (std::size_t r = 0; r < std::size(kRangeN); ++r) {
            for (int i = 0; i < kRangeCount[r]; ++i) {
                out += "below " + std::to_string(kRangeN[r]) + " " +
                       std::to_string(rng.below(kRangeN[r])) + "\n";
            }
        }
    }

    // "\n", not std::endl: no platform translation, and no per-line flush.
    std::cout << out;
    return 0;
}
