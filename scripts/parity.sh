#!/usr/bin/env bash
#
# Cross-language parity harness.
#
#   scripts/parity.sh           build all three, run, diff against the references
#   scripts/parity.sh --write   regenerate references from Python (review the diff)
#
# Only the Python implementation may regenerate references. Java and C++ are
# checked against them, never the other way round: a bug shared by two
# languages must not be able to ratify itself. See docs/spec/parity.md.

set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

ref="tests/parity/rng.seq"
cases=(menu_play menu_exit menu_word menu_empty menu_invalid)
game_cases=(game_victory game_defeat)

if [[ "${1:-}" == "--write" ]]; then
    python3 python/tools/rng_parity.py >"$ref"
    for case in "${cases[@]}"; do
        script="tests/golden/$case.script"
        python3 python/src/tsi/main.py --script "$script" --no-sound \
            --menu-only >"tests/golden/$case.txt"
        python3 python/src/tsi/main.py --script "$script" --dump-sounds --no-sound \
            >"tests/parity/sounds_$case.seq"
    done
    for case in "${game_cases[@]}"; do
        script="tests/golden/$case.script"
        python3 python/src/tsi/main.py --script "$script" --no-sound \
            >"tests/golden/$case.txt"
    done
    echo "wrote $ref, tests/golden/*.txt, tests/parity/sounds_*.seq"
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

status=0

check() {
    local label="$1" expected="$2" actual="$3"
    if diff -u <(norm "$expected") <(norm "$actual") >"$work/diff"; then
        printf 'ok:   %s\n' "$label"
    else
        printf 'FAIL: %s\n' "$label"
        cat "$work/diff"
        status=1
    fi
}

echo "== python =="
python3 python/tools/rng_parity.py >"$work/python.seq"

echo "== java =="
mkdir -p "$work/classes"
javac -cp 'java/vendor/*' -d "$work/classes" java/src/tsi/*.java
java -cp "$work/classes:java/vendor/*" tsi.RngParity >"$work/java.seq"

echo "== cpp =="
g++ -std=c++20 -O2 -Wall -Wextra -Wpedantic \
    -o "$work/rng_parity" cpp/src/rng.cpp cpp/src/rng_parity.cpp
"$work/rng_parity" >"$work/cpp.seq"

g++ -std=c++20 -O2 -pthread -Icpp/src -Icpp/vendor \
    -o "$work/tsi_game" \
    cpp/src/main.cpp cpp/src/menu.cpp cpp/src/prompt.cpp cpp/src/sound.cpp

echo
for lang in python java cpp; do
    check "rng $lang matches reference" "$ref" "$work/$lang.seq"
done

for case in "${cases[@]}"; do
    script="tests/golden/$case.script"
    for lang in python java cpp; do
        case "$lang" in
            python) cmd=(python3 python/src/tsi/main.py) ;;
            java) cmd=(java -cp "$work/classes:java/vendor/*" tsi.Main) ;;
            cpp) cmd=("$work/tsi_game") ;;
        esac

        label="$case $lang"
        if ! "${cmd[@]}" --script "$script" --no-sound --menu-only \
                >"$work/$case.$lang.txt"; then
            printf 'FAIL: %s crashed\n' "$label"
            status=1
            continue
        fi
        check "$label output" "tests/golden/$case.txt" "$work/$case.$lang.txt"

        if ! "${cmd[@]}" --script "$script" --dump-sounds --no-sound \
                >"$work/$case.$lang.seq"; then
            printf 'FAIL: %s sound trace crashed\n' "$label"
            status=1
            continue
        fi
        check "$label sounds" "tests/parity/sounds_$case.seq" \
            "$work/$case.$lang.seq"
    done
done

exit "$status"
