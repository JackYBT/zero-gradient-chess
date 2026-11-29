#!/bin/sh
# Build the engine for the CPU it will run on and place it next to its weights.
#
#   sh build_engine.sh [SOURCE_DIR] [OUTPUT_DIR]
#
# SOURCE_DIR defaults to ./engine next to this script (the vendored copy of the entry).
# The compiler flags are the entry's own build command from engine.json. -march=native means the
# binary must be built on the machine that runs it, so the Modal app calls this at container start.
set -eu

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SRC=${1:-"$HERE/engine"}
OUT=${2:-"$HERE/build"}

mkdir -p "$OUT"
(cd "$SRC" && sha256sum -c SHA256SUMS >/dev/null 2>&1 || shasum -a 256 -c SHA256SUMS >/dev/null) || {
    echo "engine sources do not match SHA256SUMS" >&2
    exit 1
}
g++ -O3 -march=native -std=c++17 -pthread -o "$OUT/engine" "$SRC/engine.cpp"
cp "$SRC/weights.npz" "$OUT/weights.npz"

# UCI handshake: the engine must load its weights and answer uciok.
if ! printf 'uci\nisready\nquit\n' | (cd "$OUT" && ./engine) | grep -q '^uciok'; then
    echo "engine built but did not answer the UCI handshake" >&2
    exit 1
fi
echo "engine ready: $OUT/engine"
