# SHRINK

Apply input-independent proofs of dead units and exact duplicate rows. Float accumulation order is retained; units merely unobserved on a sample are not pruned as lossless.

From the repository root, with `numpy`, `chess==1.11.2` and a C++17 compiler:

```sh
nice -n 10 python analysis/run.py shrink --quick
nice -n 10 python analysis/run.py shrink
```

The quick command checks 64 static positions and eight depth-5 searches per engine. The full command checks **77,723 static positions and 1,000 depth-5 searches per engine**, requiring identical integer scores, moves and node counts. `verification.json` records the actual sample sizes.

Expected reduced nonzero coefficient counts: **40,098 Neon; 79,099 Fable; 13,084 Astra**. Wiring adds **91,538; 79,099; 13,084** index values, respectively. Fable's authored first-layer units fall from **6,968 to 6,936**; the padded active loop falls from 10,128 to 6,936. Astra has no certified removable units. Its sparse encoding uses more scalar entries than its dense tensor.

The runner creates ignored `structure.json`, `verification.json`, source-integrity evidence and lossless archives. The original audit's smallest measured archives were **21,549 / 18,176 / 14,516 bytes**; compression/library versions can affect bytes. The Neon minimum is zero-only sparse, and Astra's minimum is dense compressed, rather than the most aggressively reduced sparse form.

Optional diagnostics after a full run:

```sh
nice -n 10 python analysis/shrink/benchmark.py
nice -n 10 python analysis/shrink/lossy_diagnostics.py
```

These measure timing and lossy candidates without promoting them as exact. The historical [REPORT.md](REPORT.md) and [chart](shrink-bars.png) separate graph counts, actual bytes and fixed buffer capacities. The core runner does not repeat the historical timing passes or separately reconstructed 433-position check.

## Known issues

These qualifications apply to the retained report and current implementation; they do not change the published engines or establish a new reduced engine.

1. **Coefficient counts use different sharing conventions.** [`canonical_fable()`](build_shrink.py#L10) preserves Fable's existing occupancy tying, while Neon's reduced ray tensor still repeats each blocker-square coefficient across all 12 piece types, as its [generator](../../authors/neon/neon-open-0029-1d9517f37693/make_weights.py#L351) specifies. All **14,160** remaining ray coefficients represent **1,180** repeated occupancy coefficients. Applying equivalent tying, removing the 108 placeholders below, and removing the four missed coefficients gives the accounting candidate **40,098 − 12,980 − 108 − 4 = 27,006**. **27,006 is not an implemented or equivalence-tested SHRINK result**; the current verified result remains 40,098 coefficients, plus wiring. A new representation would need its own implementation, storage accounting and equality checks.

2. **Most listed dead activation sites were already empty.** Comparing the [bound-dead selection](build_shrink.py#L30) with the [original weights](../../authors/neon/neon-open-0029-1d9517f37693/weights.npz) gives **348 of 420** pawn-map sites and **288 of 436** king-bucket sites with already-zero incoming weights and bias. Together with 20 empty H4 sites and 64 empty derived-convolution sites, **720 of 940** listed dead sites were already zero; **220** had nonzero incoming weights or bias. These are activation-site counts, not 940 newly removed useful neurons or 940 removed coefficients.

3. **The coefficient total includes 108 unused ray biases.** The [duplicate-ray rewrite](build_shrink.py#L47) redirects consumers and clears duplicate incoming rows, but deliberately leaves **108 `b1_ray = 1`** placeholders to preserve the loader's fast-path predicate. They remain inside the 40,098 count. Removing them requires changing and checking the representation/loader contract; deleting the values alone is not the verified reduction.

4. **The generic input bound misses four king-conditioned dead units.** [`legal_upper()`](common.py#L130) allows up to 32 occupied squares but ignores the king position fixed by a bucket. The [king-bucket generator](../../authors/neon/neon-open-0029-1d9517f37693/make_weights.py#L853) and [rank-seven passer units](../../authors/neon/neon-open-0029-1d9517f37693/make_weights.py#L1007) produce four pairs, **`(bucket, unit) = (24,28), (25,29), (26,30), (27,31)`**. Each retains one coefficient of 64 requiring an own pawn on the canonical own king's square (`e7`, `f7`, `g7`, `h7`, respectively). That placement is impossible; fixing the king reduces each activation upper bound from 64 to zero. These four coefficients are still present in the current reduced tensor.

5. **Lossy rankings depend strongly on the sampled positions.** [`lossy_diagnostics.py`](lossy_diagnostics.py#L28) ranks interventions on **2,200 distinct opening-book positions**; its 77,723-position activity screen is a separate measurement. Rechecking the same Astra intervention—setting `p.linear = 0` before evaluation—gives mean absolute score changes of **64.561 cp** on those book positions, **139.945 cp** on the reconstructed 433-position mixture, and **303.263 cp** on the full 77,723-position corpus. See the [residual-removal implementation](lossy_diagnostics.py#L55), [corpus construction](verify.py#L16), and [433-position result](../tracemap/causal/causal_results.csv). The full-corpus value is the difference between the two integer engine scores, not the magnitude of the floating-point residual alone. Book-only rankings therefore understate this intervention's mixed-corpus impact. Other cross-tool block comparisons also change which tensors are zeroed, so their ratios should not be attributed solely to corpus composition. None of these static changes measures Elo loss.
