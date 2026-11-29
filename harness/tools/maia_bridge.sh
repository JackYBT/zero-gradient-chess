#!/bin/zsh
# Clocked Maia bridge on Modal: Maia against clocked Stockfish, and the corrected FIXED nets against Maia.
unset HTTP_PROXY HTTPS_PROXY http_proxy https_proxy ALL_PROXY all_proxy
S=${HWCHESS_SESSION:?set HWCHESS_SESSION to the results folder}
OUT=$S/maia-bridge-modal
PY=${PYTHON:-python3}
cd "$(dirname "$0")/.."
mkdir -p $OUT
run() {  # player opponent folder
  nice -n 10 $PY -m hwchess.match --player $1 --opponent $2 --clock 10 --increment 0.1 --openings books/dev.epd \
    --first-pair 100 --pairs 20 --out $OUT/$3 --backend modal > $OUT/$3.log 2>&1
}
T=$S/transport-runs
typeset -A NETS
NETS=(astra $T/pilot-astra-20261127T2332/weights/final-weights.npz fable $T/pilot-fable-20261127T2332/weights/final-weights.npz neon $T/pilot-neon-20261128T0007/weights/ckpt_009.npz)
run maia:1100 sf:1320 maia1100-sf1320 &
run maia:1100 sf:1500 maia1100-sf1500 &
run maia:1900 sf:1500 maia1900-sf1500 &
run maia:1900 sf:1700 maia1900-sf1700 &
run maia:1900 sf:1900 maia1900-sf1900 &
for m in astra fable neon; do
  run net:${NETS[$m]}:B maia:1100 $m-maia1100 &
  run net:${NETS[$m]}:B maia:1900 $m-maia1900 &
done
wait
