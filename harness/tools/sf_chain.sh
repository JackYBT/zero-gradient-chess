#!/bin/zsh
# Clocked Stockfish chain from 1700 to 2900, so OPEN entries can be placed on the Maia-anchored scale.
unset HTTP_PROXY HTTPS_PROXY http_proxy https_proxy ALL_PROXY all_proxy
S=${HWCHESS_SESSION:?set HWCHESS_SESSION to the results folder}
OUT=$S/maia-bridge-modal
PY=${PYTHON:-python3}
cd "$(dirname "$0")/.."
for pair in "1700 1900" "1900 2100" "2100 2300" "2300 2500" "2500 2700" "2700 2900"; do
  set -- ${=pair}
  nice -n 10 $PY -m hwchess.match --player sf:$1 --opponent sf:$2 --clock 10 --increment 0.1 --openings books/dev.epd \
    --first-pair 100 --pairs ${CHAIN_PAIRS:-20} --out $OUT/sf$1-sf$2 --backend modal > $OUT/sf$1-sf$2.log 2>&1 &
done
nice -n 10 $PY -m hwchess.match --player maia:1900 --opponent sf:1320 --clock 10 --increment 0.1 --openings books/dev.epd \
  --first-pair 100 --pairs 20 --out $OUT/maia1900-sf1320 --backend modal > $OUT/maia1900-sf1320.log 2>&1 &
wait
