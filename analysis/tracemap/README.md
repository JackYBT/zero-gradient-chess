# TRACEMAP

Map the final tensors to the original generator's line numbers and concepts, then compare every tensor hash with a fresh uninstrumented build and the published reference.

From the repository root, with `numpy` and `chess==1.11.2` installed and a C++17 compiler:

```sh
nice -n 10 python analysis/run.py tracemap
# Optional static causal ablations, with no search or tuning:
nice -n 10 python analysis/run.py tracemap --causal
```

Expected hash checks: **41/41 Neon, 14/14 Fable, 7/7 Astra**, all equal. Neon's complete archive hash is `894e6697144b1669792128ea1f03be3ca436894072eb849e86fc315430cdf1ea`. Neon has 2,825,241 weight coefficients (50,811 routing entries excluded), 44,384 nonzeros and 2,780,857 zeros. Astra's active network has 13,217 values; its older unused archive is distinguished explicitly.

Outputs: each model subdirectory receives `map.csv`, `concepts.csv`, `sha256_check.json` and a summary. Large maps, raw tensor dumps and generated executables are ignored. Small concept and zero-accounting CSVs are included as reference results.

The optional causal command produces `causal/causal_results.csv` and a reconstructed 433-position suite (8 fixed positions, 200 development rows, 225 sampled game positions). This is **not** a recovered copy of the exact historical audit list. Static ablation changes are not Elo estimates or evidence of independent causal concepts. See [REPORT.md](REPORT.md).
