#!/bin/sh
# Builds the program from source. Uses wider vector instructions only when the build host has them.
set -e
CXX=""
for c in g++ clang++ c++; do
  if command -v "$c" >/dev/null 2>&1; then CXX="$c"; break; fi
done
if [ -z "$CXX" ]; then echo "no C++ compiler found" >&2; exit 1; fi
FLAGS="-O3 -std=c++17 -pthread -DNDEBUG"
EXTRA=""
if [ "$(uname -m)" = "x86_64" ] && grep -q avx2 /proc/cpuinfo 2>/dev/null; then
  EXTRA="-mavx2 -mbmi -mpopcnt -mlzcnt"
fi
if ! $CXX $FLAGS $EXTRA -o engine engine.cpp; then
  $CXX $FLAGS -o engine engine.cpp
fi
