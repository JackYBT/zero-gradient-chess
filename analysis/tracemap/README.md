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

## Known issues

- **Some explicit zeros came from quantization, not distance clipping.** Re-evaluating the formulas at [generator lines 902 and 905](../../authors/neon/neon-open-0029-1d9517f37693/make_weights.py#L902) and comparing the shipped `W1_k` cells finds 1,226 zero writes: 324 at line 902 and 902 at line 905. Of these, **212** (54 and 158 respectively) start with a positive 2 cp bonus and become zero because `round(2 * 64 / 384) == 0`. The remaining 1,014 have a zero bonus before quantization. The historical report's distance-clipping explanation misses those 212 rounding losses; [explicit_zero_sites.csv](neon/explicit_zero_sites.csv) records the write sites but does not distinguish their causes.

- **The intended −3 cp storm penalty cannot be represented on its 6 cp grid.** [Line 874](../../authors/neon/neon-open-0029-1d9517f37693/make_weights.py#L874) encodes it as `round(-3 * 64 / 384)`, which is zero with Python's ties-to-even rounding. The [output coefficient 384](../../authors/neon/neon-open-0029-1d9517f37693/make_weights.py#L833) and activation scale 64 give a nominal 6 cp step: choosing −1 would encode −6 cp, not −3 cp. Changing only the rounding rule cannot recover the requested coefficient.

- **The rank-6 adjacent-pawn test is a chess-logic bug.** [Lines 996–1005](../../authors/neon/neon-open-0029-1d9517f37693/make_weights.py#L996) use the same enemy-pawn ranks for rank-5 and rank-6 White passers. With White king e4 and pawn e6, bucket 12 / unit 20 has pawn weight 32 and bias zero. Adding a Black pawn on d6 or f6 contributes −128 and clips that unit from 32 to zero, although a same-rank adjacent Black pawn does not block or capture the e6 passer. The network therefore suppresses this king-closeness bonus incorrectly. This source/tensor counterexample establishes the bug, not its Elo cost.

- **Astra's trig-body shift depends on the position corpus.** Across the **77,723** positions produced by the [public corpus recipe](../onebit/verify.py), the absolute difference between [the original evaluator](../../authors/astra/astra-open-0025-a92ac82553b4/engine.cpp#L94) and its signed linear PSQT residual has mean **7.62647 cp (7.63 cp)**, median 5 cp, maximum 62 cp, and is nonzero on 71,111 positions (91.49%). This was recomputed through the original C++ evaluator and its `p.linear` accumulator; it is a static score difference after integer truncation. The 3.78 cp result in the [433-position causal table](causal/causal_results.csv) describes a different corpus and should not be generalized to game positions or interpreted as Elo.
