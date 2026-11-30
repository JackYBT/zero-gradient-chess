# SHRINK — lossless handwritten chess network audit

Prepared 2026-11-29 PT. Source release commit `db38806`; final entries Neon `1d9517f37693`, Fable `736d69c3f0a6`, Astra `a92ac82553b4`.

## What can safely be said

The reduced representations retain **40,098 nonzero coefficients for Neon, 79,099 for Fable, and 13,084 for Astra**. Wiring is additional: **91,538 / 79,099 / 13,084 index values**, respectively. These counts include biases and other numeric network constants as coefficients.

The smallest measured portable tensor archives are **21,549 bytes / 18,176 bytes / 14,516 bytes**, respectively. These are model-data archives, not whole executables or runtime memory measurements. Smaller graphs and smaller compressed files are different objectives: Neon's zero-only archive compresses better than its more deeply reduced graph, and dense byte compression beats a sparse index list for Astra. These are achievable sizes, **not a proof of the globally smallest possible program or encoding**.

Every executed lossless comparison passed: **77,723 unique static positions**, the **reconstructed 433-position suite**, **1,000 depth-5 searches per engine**, and additional depth-8 checks on 100 positions in four timing passes. Scores, best moves and node counts match exactly. **The exact historical 02:00 audit's 433-position list was not recovered**, so that particular replay remains unverified. Today's reconstructed set is explicitly distinguished below.

This establishes evaluation and deterministic fixed-depth search equivalence. Timed games can choose different moves when speed changes the completed search depth. No games, training, fitting, auto-tuning, internet access, Modal calls or paid compute were run.

## 1. Stored numbers: include the wiring

A “stored number” means one coefficient or one integer routing/address value; dtype widths differ. Metadata bytes, tensor dimensions and executable code are excluded from scalar counts and included where applicable in file-byte counts.

| Net | Materialized before | Zero-only sparse | Reduced sparse after | Before / after |
|---|---:|---:|---:|---:|
| Neon | 2,876,052 | 139,579 | 131,636 | 21.849× |
| Fable | 171,843 | 159,046 | 158,198 | 1.086× |
| Astra | 13,217 | 26,168 | 26,168 | 0.505× |

Neon's after total is 40,098 coefficient values + 40,098 sparse coordinates + 50,811 original L2 routing entries + 629 new alias-routing values. Fable's after total is 79,099 values + 79,099 addresses (59,448 edge addresses and 19,651 other sparse coordinates). Astra's sparse total is 13,084 values + 13,084 coordinates: its dense matrix has too few zeros to make a simple sparse index list worthwhile.

| Net | Provenance coefficient slots | Original nonzero coefficients, provenance convention | Zero-only stored values | Reduced stored values |
|---|---:|---:|---:|---:|
| Neon | 2,825,241 | 44,384 | 44,384 | 40,098 |
| Fable | 176,305 | 159,607 | 79,523 | 79,099 |
| Astra | 13,217 | 13,084 | 13,084 | 13,084 |

**Fable's counting convention matters.** Its published 176,305 counts each tied occupancy weight twelve times and phase constants twice. Its engine already shares those occupancy weights. Our storage representation retains that sharing, includes the original padded hidden arrays in “before,” and has 112,019 coefficient slots + 59,824 edge addresses before reduction. Zero-only storage has 79,523 coefficient values; the new graph reductions remove only **424 additional stored coefficient values**, leaving 79,099. It would be misleading to credit the entire difference from 176,305 to 79,099 to this audit. The original provenance count has 159,607 nonzeros; that count also repeats tied weights.

## 2. Actual bytes and compression ratios

All figures are exact bytes, not KB. “Materialized” is our reproducible tensor container with dtype/shape metadata; Fable and Astra do not ship standalone files for their active weights. Both build the active net at startup. The unused Astra `weights.npz` is excluded.

| Net | Materialized before bytes | Same before, zlib-compressed | Zero-only sparse bytes | Reduced sparse bytes | Materialized / reduced |
|---|---:|---:|---:|---:|---:|
| Neon | 4,624,249 | 47,401 | 21,549 | 22,464 | 205.85× |
| Fable | 467,165 | 116,288 | 20,037 | 18,176 | 25.70× |
| Astra | 53,174 | 14,516 | 14,814 | 14,814 | 3.59× |

- Neon really ships a **57,801-byte** compressed `weights.npz`. Its smallest measured equivalent archive, 21,549 bytes, is **2.682× smaller (62.7% fewer bytes)**. The structurally reduced archive is 22,464 bytes, **2.573× smaller (61.1% fewer bytes)**. “98.4% zeros” does not mean another 98.4% reduction of the already-compressed shipped file.
- Fable's smallest archive is `artifacts/fable-reduced.sparse` (**18,176 bytes**). Its zero-only archive is 20,037 bytes; structural pruning plus packing saves 1,861 bytes (9.3%) relative to that already-sparse representation.
- Astra's smallest measured archive is `artifacts/astra-materialized.zlib` (**14,516 bytes**), versus 14,814 for the sparse form. Its formula-generated dense net has **no certified removable units** in this audit. The original generator is another compact description; these figures concern portable materialized tensors, not a shortest generative program.

The sparse codec is in `common.py`: exact scalar bit patterns, delta-coded flat uint32 coordinates, existing routing arrays, JSON tensor metadata, then zlib level 9. Signed zero is preserved if present. Fable's already-sparse edge-value lists have one address per value, not a redundant second index list. Every encode/decode round trip compares shape, dtype and raw bytes exactly.

The compact archive format is an interchange format, not a new native engine loader. For testing, Neon is expanded back into the author's NPZ layout plus alias tables; its actual test NPZ is **58,101 bytes**, versus 57,801 originally. Fable's reduced builder and Astra's generated float tables materialize the verified tensors inside their test executables. The small archive sizes require the supplied decoder and exclude its code; they do not describe smaller directly runnable installations.

Model archives exclude executable/search code and the Python decoder. The executable-size result is **not** a shrink: Neon 242,936→243,000, Fable 150,072→216,504, Astra 128,232→161,304 bytes. The experiment uses explicit generated tables and copy/alias plumbing for reviewability. No claim of total installed-size or peak-memory reduction is made. Fixed buffer capacities remain for all three nets; Fable's active loop length falls, but its `NMAX=16384` arrays remain.

## 3. Provably dead units and exact duplicates

### Neon

Its declared scalar activation sites total **11,158**, reduced to **9,807 unique live sites**. This graph count includes 24 linear-skip channels; 518 rays; 1,024 pawn-map sites; 512 pawn-structure units; 32×48 king-bucket sites; 2×64 safety sites; 22×64 derived-convolution sites; 92×64 pooled-convolution sites; 8×3 mobility units; and 96 paired H4 gates. Bilinear L2 routing edges and final outputs are excluded. Runtime arrays retain their original dimensions: this is not a physical allocation count.

| Reduction | Sites | Proof / implementation |
|---|---:|---|
| Pawn-map units cannot activate | 420 | Integer upper bound ≤0; replace their incoming weights/bias with zero. |
| King-bucket units cannot activate | 436 | Same bound in each mirrored bucket; includes already-zero sites. |
| H4 units have no outgoing edge | 20 | All three `W4_out` coefficients are zero; original loader already omits them. |
| Last derived-convolution row is zero and unused | 64 | `W3a[21]` and bias are zero; no `W3b[:,76]` consumer. Already contains no stored nonzeros. |
| Duplicate rays | 108 | Identical incoming integer row and bias; redirect L2 edges to the first representative. Keep harmless b=1 placeholders so the existing loader's fast-path predicate stays true. |
| Duplicate pawn-structure units | 20 | Identical preactivation and clip; sum integer outgoing coefficients, remove the duplicate row. |
| Duplicate pawn-map units | 220 | Compute one exact integer accumulator, copy to original consumer sites using 440 routing values. |
| Duplicate king-bucket units | 63 | Same within a bucket; 189 routing values restore the exact original consumer values. |

**Bound proof:** for each affine row, take the maximum weight among the 12 piece types on each square, clamp negative maxima to zero, sum the largest 32 square maxima, and add the bias. Any legal chess position occupies at most 32 squares with at most one piece on each square; ignoring king, pawn-rank and piece-count constraints enlarges the admissible set, so this is a valid upper bound. If the result is ≤0, its clipped ReLU is exactly zero for every legal input. All affected preactivations and partial sums fit their integer accumulators: pawn-map −15…2 (int8), king −1152…1449 (int16), pawn-structure −3136…384 (int16), rays −5…1 (int8). Full row lists and bounds are in `structure.json`; the symmetric lower/upper range check is in `integer-range-proof.json`.

Duplicate merging uses exact byte-equal incoming rows and identical biases/clips. Integer pawn-structure head partial sums are bounded by 925,824, below signed int32 range. Outgoing merged coefficients fit int16. Float multiply/add order is preserved. No float output weights are algebraically combined. H4 has no complete live duplicate gate pair; shared partial dot products were already handled by the author.

**Important graph check:** king units 2–13 have zero `W_k_out`, but also feed `U[34:46]` and `U[47:59]`. They are not dead merely because that output matrix is zero. They remain unless an activation bound or exact within-bucket alias applies.

### Fable

**6,968 authored first-layer units → 6,936**, plus eight unchanged second-layer units. The active padded loop spans **10,128 → 6,936 slots**: 3,160 padding slots, 16 authored units with no outgoing weight, and 16 duplicate units are removed from the evaluated graph. The allocated buffer capacity stays at 16,384 slots. No additional authored unit passed the conservative never-activates bound. The 16 exact duplicate pairs are listed in `structure.json`.

The integer proof preserves the four output sums and nonlinear king-response inputs. The largest merged clipped activation × output weight is **1,040**, safe even for the int16 vector-product path. The conservative absolute output-sum bound is **978,496**, safe in int32. Equal integer sums preserve the existing divisions, clipping and side-to-move transformation exactly. Builder edge ordering is repacked after compaction; search code is unchanged.

### Astra

**16 first-layer + 8 second-layer units → the same 24 units.** No outgoing-zero units, exact duplicate units or certified never-active units were found. Its second layer already uses the author's exact sparse specialization. The experiment's reduced build initializes floats from decoded bit patterns; its operation order stays unchanged. Shape, dtype and tensor bytes round-trip exactly. This audit does not prove every conceivable algebraic simplification impossible.

## 4. Verification ledger

| Check | Result | Evidence |
|---|---|---|
| Sparse encode/decode, all three nets | PASS | `structure.json`; exact tensor-byte comparisons in `common.py` |
| Astra startup tensors under the test engine's native build flags | PASS | `astra-startup-proof.json`; all 13,217 float bit patterns match before, after and the archived tensors |
| Static eval on large corpus, per net | PASS — 77,723 / 77,723 | `verification.json`; `checks/*-eval-77723.txt` |
| Reconstructed audit suite, per net | PASS — 433 / 433 | `audit433-verification.json`; `audit_433.fen` |
| Exact historical 02:00 audit's 433-position replay | **FAIL TO ESTABLISH** | Historical verdict retains composition and scores, not the located FEN list; reconstructed suite is different |
| Best move AND node count, depth 5, per net | PASS — 1,000 / 1,000 | `checks/*-search.jsonl`; every position resets TT and search history |
| Additional depth-8 equivalence | PASS — 100 positions × 4 timing passes / net | `checks/*-benchmark-*.json`; moves, nodes and depth checked |
| Fable incremental vs scratch evaluation | PASS | Both scores compared on every static-test row |
| Diagnostic instrumentation vs original eval | PASS | Lossy probes' baseline output checked against the actual engines |
| Release author files used here unchanged | PASS | `source-integrity.json`; 48 baseline source hashes and release copies compared |
| Integer accumulator range proof | PASS | `integer-range-proof.json`; legal-input bounds exclude overflow in all four modified Neon integer blocks |
| Chart dimensions and visual inspection | PASS | 1600×900 PNG, light background, zero baseline, counts and normalized axis labeled |
| HTML structure and offline resources | PASS | Three tables; embedded PNG; UTF-8; no external resource references |
| HTML browser rendering | NOT RUN | No browser was launched under the strict two-thread/process cap; layout in a browser remains unverified. HTML source was checked, and the chart was rendered and visually inspected |
| Lossy Elo tests | NOT RUN — plan only | No games and no paid compute |

Corpus: all 3,400 book rows (`dev.epd` 200, `heldout.epd` 1,000, `eval.epd` 2,000, `final.epd` 200), eight provenance FENs, and every retained ply of the three entries' shipped development rating games. There are **2,200 distinct book FENs**, because the book files overlap; all sources deduplicate to **77,723 unique FENs**. Every large-corpus FEN passes python-chess legality validation. The search corpus is all 1,000 distinct nonterminal heldout-book FENs. Source hashes and game paths are in `positions.json`; exact FEN files are retained here.

TRACEMAP's separately reconstructed 433 positions are eight provenance FENs + 200 dev rows + 225 sampled Neon game positions. All 433 occur in our larger set. SHA-256: `b0ebb25315020c603976706cac88e2ae3bffbdd301a4f28521cb0022c758f294`. We copied TRACEMAP's outputs read-only and made no changes to its folder. Its reconstruction does not identify the historical audit's exact eight hand FENs: that verdict's first-eight scores are different. The larger test and proof support the result; they do not turn the missing historical replay into a measured pass.

Timing is a historical measurement, not an isolated performance experiment. Compiler flags and platform affect throughput and binary sizes.

## 5. Single-thread search speed

NPS = total searched nodes / wall seconds from `go` to `bestmove`, excluding startup, TT clearing and position setup. Depth 8, first 100 heldout positions, order before/after/after/before. Values are the mean of two per-version pass rates.

| Net | Before NPS | After NPS | After / before | Nodes per 100-position pass |
|---|---:|---:|---:|---:|
| Neon | 742,371 | 657,376 | 0.886× | 1,742,363 |
| Fable | 633,112 | 635,247 | 1.003× | 672,172 |
| Astra | 1,329,005 | 1,224,879 | 0.922× | 4,419,245 |

Ranges across the two passes: Neon before 698,361–786,381, after 598,723–716,029; Fable before 614,724–651,500, after 535,392–735,103; Astra before 1,199,751–1,458,260, after 1,095,021–1,354,736. These wide and overlapping ranges do not establish a speedup. Neon's alias work can add overhead; Fable's compact units can help, but the measurements are noisy. The depth-5 full-corpus timings are also retained in `verification.json`. Do not advertise a search-speed improvement from this audit.

## 6. Further pruning: measured candidates, not lossless edits

The following are fixed descriptive ablations, evaluated independently against the original net. No parameters were fitted and no candidate was selected for deployment. Normal ablations use the **2,200 unique book positions**; never-fired screening uses all **77,723**. Lower mean static change ranks earlier within each net; this is not an Elo estimate.

| Net | Candidate | Positions | Mean absolute change, cp | Maximum change, cp | Changed positions |
|---|---|---:|---:|---:|---:|
| Neon | Observed never-fired H4 gates | 77,723 | 0.000 | 0 | 0 |
| Neon | Weights of magnitude <= 0.015625 | 2,200 | 9.451 | 96 | 1,656 |
| Neon | Entire pawn-structure readout | 2,200 | 11.205 | 121 | 1,975 |
| Neon | Entire king-perspective input block | 2,200 | 16.603 | 225 | 1,976 |
| Neon | Weights of magnitude <= 0.125 | 2,200 | 18.784 | 481 | 2,128 |
| Neon | All H4 middle/endgame outputs | 2,200 | 23.749 | 511 | 2,142 |
| Fable | All observed never-fired units | 77,723 | 0.000 | 0 | 0 |
| Fable | Entire nonlinear king-response block | 2,200 | 7.950 | 338 | 1,500 |
| Fable | All pawn-only hidden units | 2,200 | 13.602 | 162 | 2,067 |
| Fable | First-layer weights of magnitude <=2 | 2,200 | 16.870 | 96 | 2,121 |
| Astra | All observed never-fired units | 77,723 | 0.000 | 0 | 0 |
| Astra | First mirrored projection pair | 2,200 | 0.005 | 2 | 9 |
| Astra | First-layer weights of magnitude <=0.125 | 2,200 | 0.070 | 1 | 153 |
| Astra | Entire piece-square residual | 2,200 | 64.561 | 1010 | 2,119 |

Fable has **36 live units never observed firing** on the large corpus; their original indices are in `lossy-diagnostics.json`. They are **retained in the lossless net**. Astra has zero never-fired hidden units on this corpus. Neon has zero never-fired active H4 gates; only H4 was empirically screened, so this is not a whole-net absence claim. A zero-count “remove all never-fired” row is an empty intervention, not a pruning opportunity.

Neon's early activity diagnostic mistakenly treated unused, uninitialized `U` slots as dense input; zero × NaN contaminated the screen. That diagnostic was rejected, then corrected to read only nonzero connections. Its corrected probe matches the original engine, and the final H4 never-fired count is zero. `lossy-diagnostics.log` preserves the warning; `lossy-diagnostics-corrected.log` and `lossy-diagnostics.json` contain the corrected results. No failed diagnostic was promoted to a lossless claim.

## 7. Proposed Elo test — spend nothing now

1. Freeze one candidate per net after independent code review. Prefer Fable's never-fired units as a small-risk candidate; Astra's first mirrored projection pair has tiny static changes; Neon requires accepting a meaningful measured static change. Do not turn this screening into automatic tuning.
2. Run a **400-game screening batch per candidate** at one thread, 10+0.1, maximum 400 plies, paired openings with colours reversed: 200 vs its unchanged original, 100 vs another unchanged final net of similar strength, and 100 vs the nearest locally retained Stockfish rung. Verify move legality and engine health. Any measured degradation is recorded.
3. For a candidate worth testing further, freeze it and run **10,000 confirmation games against its own unchanged original**, 5,000 colour-swapped opening pairs from a fresh frozen opening set disjoint from diagnostic and screening positions. No fitting or candidate changes during confirmation. Report paired score and a 95% one-sided lower Elo bound; require that bound above **−10 Elo** before claiming non-inferiority. Paired bootstrap by opening handles pairing; add games only under a separately approved plan if precision is insufficient.
4. The 10,000-game count gives roughly 10-Elo non-inferiority sensitivity near equal strength under an independent worst-variance planning approximation (about 88% power at true Δ=0); real draws and opening correlations change power. It is a plan, not a guaranteed confidence interval.
5. Conservative CPU budget: each capped game allocates at most 20 + 0.1×400 = **60 seconds of total move clock**, so **10,400 games ≤173.3 single-core hours per candidate**, plus measured startup/arbiter overhead. One serial match respects the two-engine-process allowance; plan about 7.2 days at that ceiling per candidate, 520 core-hours for three. Existing local CPU has **$0 provider charge**; electricity/opportunity cost is not priced. No Modal rate was fetched or assumed, and no Modal launch is proposed as already authorized. No games were run here.

## Reproduction

See [README.md](README.md) for portable commands. Retained measurements describe the original audit; runtime and binary sizes vary by platform.
