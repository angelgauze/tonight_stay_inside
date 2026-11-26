#!/usr/bin/env bash
#
# Cross-language parity harness.
#
#   scripts/parity.sh           build all three, run them, diff against the reference
#   scripts/parity.sh --write   regenerate tests/parity/rng.seq from Python
#
# Only the Python implementation may regenerate the reference. Java and C++ are
# checked against it, never the other way round: a bug shared by two languages
# must not be able to ratify itself. See docs/spec/parity.md.

set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

ref="tests/parity/rng.seq"

if [[ "${1:-}" == "--write" ]]; then
    python3 python/tools/rng_parity.py >"$ref"
    echo "wrote $ref"
    echo "review the diff before committing it"
    exit 0
fi

if [[ ! -f "$ref" ]]; then
    echo "missing $ref" >&2
    echo "run: scripts/parity.sh --write" >&2
    exit 1
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# CRLF is a platform detail, not a parity failure.
norm() { sed 's/\r$//' "$1"; }

echo "== python =="
python3 python/tools/rng_parity.py >"$work/python.seq"

echo "== java =="
mkdir -p "$work/classes"
javac -d "$work/classes" java/src/tsi/Rng.java java/src/tsi/RngParity.java
java -cp "$work/classes" tsi.RngParity >"$work/java.seq"

echo "== cpp =="
g++ -std=c++20 -O2 -Wall -Wextra -Wpedantic \
    -o "$work/rng_parity" cpp/src/rng.cpp cpp/src/rng_parity.cpp
"$work/rng_parity" >"$work/cpp.seq"

echo
status=0
for lang in python java cpp; do
    if diff -u <(norm "$ref") <(norm "$work/$lang.seq") >"$work/$lang.diff"; then
        printf 'ok:   %-7s matches %s\n' "$lang" "$ref"
    else
        printf 'FAIL: %-7s differs from %s\n' "$lang" "$ref"
        cat "$work/$lang.diff"
        status=1
    fi
done

exit "$status"
