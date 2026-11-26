package tsi;

/**
 * SplitMix64 PRNG.
 *
 * <p>Must stay byte-identical to {@code python/src/tsi/rng.py} and
 * {@code cpp/src/rng.hpp}. See docs/spec/parity.md.
 *
 * <p>Do not replace this with {@link java.util.Random}. Java's LCG, Python's
 * Mersenne Twister, and C++'s {@code std::mt19937} are three different
 * generators, and "identical playthroughs" would become impossible.
 *
 * <p>Java has no unsigned integers, but {@code long} wraps exactly like
 * {@code uint64_t} and {@code >>>} is a logical shift, so the algorithm works
 * unchanged. Do not substitute {@code >>} for {@code >>>}.
 */
public final class Rng {

    private static final long GAMMA = 0x9E3779B97F4A7C15L;
    private static final long MIX1 = 0xBF58476D1CE4E5B9L;
    private static final long MIX2 = 0x94D049BB133111EBL;

    private long state;

    public Rng(long seed) {
        this.state = seed;
    }

    /** Advance the stream and return the next 64-bit value. */
    public long nextU64() {
        state += GAMMA;
        long z = state;
        z = (z ^ (z >>> 30)) * MIX1;
        z = (z ^ (z >>> 27)) * MIX2;
        return z ^ (z >>> 31);
    }

    /**
     * Return a value in [0, n). Consumes exactly one 64-bit draw.
     *
     * <p>The multiply-shift keeps the high 32 bits of the draw, so {@code n}
     * must stay below 2^31. An {@code int} argument cannot exceed that.
     */
    public int below(int n) {
        if (n < 1) {
            throw new IllegalArgumentException("below(n) requires n >= 1, got " + n);
        }
        return (int) (((nextU64() >>> 32) * n) >>> 32);
    }

    /** Return a value in [1, 6]. Consumes exactly one 64-bit draw. */
    public int d6() {
        return below(6) + 1;
    }

    /**
     * Format as 16 lowercase hex digits.
     *
     * <p>Deliberately not {@code String.format("%016x", v)}: that consults the
     * default locale, which can change the digits.
     */
    public static String hex16(long value) {
        String hex = Long.toUnsignedString(value, 16);
        StringBuilder out = new StringBuilder(16);
        for (int i = hex.length(); i < 16; i++) {
            out.append('0');
        }
        return out.append(hex).toString();
    }
}
