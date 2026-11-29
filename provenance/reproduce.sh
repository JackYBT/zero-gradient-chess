#!/bin/sh
# Regenerates every PURE NET entry's weights from the author's own code and checks them.
#
#   sh provenance/reproduce.sh            (needs python3 with numpy, and a C++17 compiler)
#
# Works on temporary copies; nothing under authors/ is modified. Results go to
# provenance/build/ (one JSON per check plus regenerate-results.json). Exit status 0 means
# every check passed. Override the tools with PYTHON=... and CXX=... if needed.
set -eu

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(dirname -- "$HERE")
PY=${PYTHON:-python3}
CXX=${CXX:-c++}
REGEN="$HERE/regen"
OUT="$HERE/build"
EXPECTED="$HERE/REGENERATE.json"
NEON="$ROOT/authors/neon/neon-open-0029-1d9517f37693"
ASTRA="$ROOT/authors/astra/astra-open-0025-a92ac82553b4"
FABLE="$ROOT/authors/fable/fable-open-1006-736d69c3f0a6"
DEV_BOOK="$ROOT/harness/books/dev.epd"

WORK=$(mktemp -d "${TMPDIR:-/tmp}/provenance.XXXXXX")
trap 'rm -rf "$WORK"' EXIT INT TERM
rm -rf "$OUT"
mkdir -p "$OUT"
status=0
check() { "$@" || status=1; }

echo "== Neon: run make_weights.py in a copy and compare with the shipped weights.npz"
cp -R "$NEON" "$WORK/neon"
rm "$WORK/neon/weights.npz"
(cd "$WORK/neon" && "$PY" make_weights.py > "$OUT/neon-make_weights.log" 2>&1)
check "$PY" "$REGEN/regen.py" npz --label neon --regenerated "$WORK/neon/weights.npz" \
    --shipped "$NEON/weights.npz" --shipped-name authors/neon/neon-open-0029-1d9517f37693/weights.npz \
    --out "$OUT/neon.json"
echo "== Neon: the engine, reading the regenerated file, matches the generator's reference forward pass"
"$PY" "$REGEN/regen.py" uci-script --dev-book "$DEV_BOOK" --out "$WORK/uci-eval.txt"
(cd "$WORK/neon" && "$CXX" -O3 -march=native -std=c++17 -pthread -o engine engine.cpp)
(cd "$WORK/neon" && ./engine < "$WORK/uci-eval.txt" > "$WORK/neon-eval.out")
check "$PY" "$REGEN/regen.py" neon-evals --entry-copy "$WORK/neon" --engine-output "$WORK/neon-eval.out" \
    --dev-book "$DEV_BOOK" --out "$OUT/neon-evals.json"

echo "== Astra: dump the network the engine builds at start-up (pure_network.h, initPure)"
cp -R "$ASTRA" "$WORK/astra"
for level in O3 O0; do
    "$CXX" -std=c++17 "-$level" -I"$WORK/astra" -I"$REGEN" "$REGEN/astra_dump.cpp" -o "$WORK/astra_dump_$level"
    mkdir -p "$OUT/astra-engine-net-$level"
    "$WORK/astra_dump_$level" "$OUT/astra-engine-net-$level"
done
check "$PY" "$REGEN/regen.py" dump-pair --label astra-engine-net \
    --first "$OUT/astra-engine-net-O3" --second "$OUT/astra-engine-net-O0" \
    --first-name "c++ -O3" --second-name "c++ -O0" --expected "$EXPECTED" --out "$OUT/astra-engine-net.json"

echo "== Astra: replay the literal edit log that produced the shipped (unused) weights.npz"
check "$PY" "$REGEN/regen.py" astra-replay --edits "$REGEN/astra_seed_edits.json" \
    --out-npz "$WORK/astra-seed-replayed.npz" --out "$OUT/astra-seed-replay.json"
check "$PY" "$REGEN/regen.py" npz --label astra-seed --regenerated "$WORK/astra-seed-replayed.npz" \
    --shipped "$ASTRA/weights.npz" --shipped-name authors/astra/astra-open-0025-a92ac82553b4/weights.npz \
    --out "$OUT/astra-seed.json"
"$PY" "$REGEN/regen.py" astra-overlap --engine-dump "$OUT/astra-engine-net-O3" \
    --seed-npz "$ASTRA/weights.npz" --out "$OUT/astra-engine-vs-seed.json"

echo "== Fable: dump the tensors engine.cpp writes at start-up (build_units, init_net)"
cp -R "$FABLE" "$WORK/fable"
for level in O3 O0; do
    "$CXX" -std=c++17 "-$level" -pthread -I"$WORK/fable" -I"$REGEN" "$REGEN/fable_dump.cpp" -o "$WORK/fable_dump_$level"
    mkdir -p "$OUT/fable-net-$level"
    "$WORK/fable_dump_$level" "$OUT/fable-net-$level"
done
check "$PY" "$REGEN/regen.py" dump-pair --label fable-net \
    --first "$OUT/fable-net-O3" --second "$OUT/fable-net-O0" \
    --first-name "c++ -O3" --second-name "c++ -O0" --expected "$EXPECTED" --out "$OUT/fable-net.json"

echo "== Fable: the unmodified engine's eval equals a forward pass over the dumped tensors"
(cd "$WORK/fable" && sh build.sh && mv engine engine_author_build)
(cd "$WORK/fable" && "$CXX" -O0 -std=c++17 -pthread -o engine_O0 engine.cpp)
"$WORK/fable/engine_author_build" < "$WORK/uci-eval.txt" > "$WORK/fable-author-build.out"
"$WORK/fable/engine_O0" < "$WORK/uci-eval.txt" > "$WORK/fable-O0.out"
check "$PY" "$REGEN/regen.py" fable-evals --dump "$OUT/fable-net-O3" --dev-book "$DEV_BOOK" \
    --engine-outputs "$WORK/fable-author-build.out" "$WORK/fable-O0.out" \
    --build-names author_build_sh O0 --out "$OUT/fable-evals.json"

echo "== Summary"
check "$PY" "$REGEN/regen.py" summary --build "$OUT" --compiler "$("$CXX" --version 2>&1 | head -n 1)"
exit $status
