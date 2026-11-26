package tsi;

/**
 * Emit the canonical RNG parity sequence.
 *
 * <p>Must match {@code tests/parity/rng.seq} exactly. See
 * docs/spec/parity.md for the format and the rationale.
 */
public final class RngParity {

    private static final long[] SEEDS = {
        0x0L, 0x1L, 0x2AL, 0xDEADBEEFCAFEBABEL
    };

    private static final int U64_PER_SEED = 8;

    private static final int[] RANGE_N = {6, 100, 1};
    private static final int[] RANGE_COUNT = {20, 20, 3};

    public static void main(String[] args) {
        StringBuilder out = new StringBuilder();

        for (long seed : SEEDS) {
            Rng rng = new Rng(seed);
            out.append("seed ").append(Rng.hex16(seed)).append('\n');

            for (int i = 0; i < U64_PER_SEED; i++) {
                out.append("u64 ").append(Rng.hex16(rng.nextU64())).append('\n');
            }

            for (int r = 0; r < RANGE_N.length; r++) {
                for (int i = 0; i < RANGE_COUNT[r]; i++) {
                    out.append("below ").append(RANGE_N[r]).append(' ')
                       .append(rng.below(RANGE_N[r])).append('\n');
                }
            }
        }

        // print(), not println(): PrintStream translates line separators only
        // in println, and parity means LF everywhere.
        System.out.print(out);
        System.out.flush();
    }

    private RngParity() {
    }
}
