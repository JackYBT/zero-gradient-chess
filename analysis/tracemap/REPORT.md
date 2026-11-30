# TRACEMAP Report: Program-to-Weights Provenance for Handwritten Chess Nets

Links to maps, tensor-check JSON and position lists refer to generated files available after the reproduction commands in [README.md](README.md); those outputs are not distributed.

Prepared 2026-11-29.

Scope: the three final PURE NET hand-written chess networks in `the repository`:
- **Neon** (`neon-open-0029`, commit `1d9517f37693`): `authors/neon/neon-open-0029-1d9517f37693/make_weights.py`
- **Fable** (`fable-open-1006`, commit `736d69c3f0a6`): `authors/fable/fable-open-1006-736d69c3f0a6/engine.cpp`
- **Astra** (`astra-open-0025`, commit `a92ac82553b4`): `authors/astra/astra-open-0025-a92ac82553b4/pure_network.h` (the 13,217-value engine net, NOT the older unused `weights.npz`)

No training or automated tuning was used.

## 1. Executive Summary & Headline Counts

| Net | Generator | Tensors Checked | SHA-256 Verdict | Total Values | Weight Values | Nonzero Weights | Zero Share | Units / Channels | Active Eval Engine Match |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| **Neon** (`neon-open-0029`) | `make_weights.py` (Python) | 41 / 41 + `.npz` | **PASS (100% bit-identical)** | 2,876,052 | 2,825,241 (+50,811 L2 indices) | 44,384 | 98.429% | 3,931 active units/ch + 12,312 L2 edges | `eval_fen_ref` verified 58/58 by `reproduce.sh`; 24/24 symmetry checks passed |
| **Fable** (`fable-open-1006`) | `engine.cpp` `Builder` (C++17) | 14 / 14 (`-O3` & `-O0`) | **PASS (100% bit-identical)** | 8,062,515 dumped (176,305 author params) | 176,305 | 159,607 | 9.471% | 6,968 active units (in 10,128 SIMD-8 slots) | Vectorized forward pass matches `regen.py::fable_value` exactly |
| **Astra** (`astra-open-0025`) | `pure_network.h` `initPure()` (C++17) | 7 / 7 (`-O3` & `-O0`) | **PASS (100% bit-identical)** | 13,217 | 13,217 | 13,084 | 1.006% | 12 PSQT planes + 16 H1 + 8 H2 | Python float32 matches C++ `-O3` on **433 / 433** positions (`max_diff = 0 cp`) |

## 2. Bit-Identical SHA-256 Verification (Step 2)

Every instrumented copy was verified against BOTH (a) a fresh run of the unmodified generators in `tracemap/ref_build/` (replicating `provenance/reproduce.sh` without touching the release tree) and (b) the recorded per-tensor SHA-256 hashes in `provenance/REGENERATE.json` (plus the shipped `weights.npz` for Neon).

### 2.1 Neon (`neon-open-0029`) — 41 / 41 Tensors + Container `.npz` Bit-Identical

- Container `.npz` SHA-256 (traced == ref == shipped): `894e6697144b1669792128ea1f03be3ca436894072eb849e86fc315430cdf1ea` (match: `True`)
- All 41 tensors identical: `True` (full JSON: [neon/sha256_check.json](neon/sha256_check.json))

| Tensor | Dtype | Shape | Elements | SHA-256 (first 16 hex) | Match |
|---|---|---|---:|---|---|
| `W1_k` | `int16` | `[32, 768, 48]` | 1,179,648 | `007828851b38766c` | PASS |
| `W1_psq` | `int8` | `[768, 1024]` | 786,432 | `6500477319c883dc` | PASS |
| `W1_pstruct` | `int16` | `[768, 512]` | 393,216 | `a53e76f4c2461543` | PASS |
| `W1_ray` | `int8` | `[768, 518]` | 397,824 | `992862ea136764cd` | PASS |
| `W3a` | `int8` | `[22, 55]` | 1,210 | `b95f45528f690fc3` | PASS |
| `W3b` | `int8` | `[92, 77]` | 7,084 | `0804c7a1aecde02f` | PASS |
| `W4_out` | `float32` | `[3, 96]` | 288 | `8455c0e097d47b95` | PASS |
| `W4a` | `float32` | `[96, 162]` | 15,552 | `baf930b5f24de735` | PASS |
| `W4b` | `float32` | `[96, 162]` | 15,552 | `ecf88b31b536e504` | PASS |
| `W_k_out` | `int16` | `[48, 3]` | 144 | `387b41f82c71ba51` | PASS |
| `W_lin` | `int32` | `[768, 24]` | 18,432 | `80a5c1354328dce7` | PASS |
| `W_mob_1` | `float32` | `[8, 3]` | 24 | `b7fafaeeb54c2995` | PASS |
| `W_mob_eg` | `float32` | `[8, 3]` | 24 | `1648136a1d471e11` | PASS |
| `W_mob_mg` | `float32` | `[8, 3]` | 24 | `c5205576998fa06d` | PASS |
| `W_out_lin` | `float32` | `[2, 162]` | 324 | `9c76a73c4ee6c6cc` | PASS |
| `W_pstruct_out` | `int16` | `[512, 10]` | 5,120 | `1717ca6f46a3eda2` | PASS |
| `W_safe` | `int8` | `[2, 28]` | 56 | `cf30bcfb16c6edbb` | PASS |
| `Z_const` | `uint8` | `[5, 64]` | 320 | `ed603b41c185b2ef` | PASS |
| `b1_k` | `int16` | `[32, 48]` | 1,536 | `864e417ac01e5bd6` | PASS |
| `b1_psq` | `int8` | `[1024]` | 1,024 | `a4fb6f07dc4520c2` | PASS |
| `b1_pstruct` | `int16` | `[512]` | 512 | `55f184a141aa6d58` | PASS |
| `b1_ray` | `int8` | `[518]` | 518 | `18fa9e852c1c748e` | PASS |
| `b3a` | `int8` | `[22]` | 22 | `6a4875ddaceaa91f` | PASS |
| `b3b` | `int8` | `[92]` | 92 | `9b3b716e0224cd75` | PASS |
| `b4_out` | `float32` | `[3]` | 3 | `caccb9a8fbd24011` | PASS |
| `b4a` | `float32` | `[96]` | 96 | `1dd7485b192b662a` | PASS |
| `b4b` | `float32` | `[96]` | 96 | `1eb07305d75e97f9` | PASS |
| `b_lin` | `int32` | `[24]` | 24 | `2ea9ab9198d16380` | PASS |
| `b_mob_1` | `float32` | `[8, 3]` | 24 | `53b221863a7bc942` | PASS |
| `b_mob_eg` | `float32` | `[8]` | 8 | `1cd93279b47c6444` | PASS |
| `b_mob_mg` | `float32` | `[8]` | 8 | `b58107cc56c6fab6` | PASS |
| `b_out_lin` | `float32` | `[2]` | 2 | `7ee542206bea6e25` | PASS |
| `b_safe` | `int8` | `[2]` | 2 | `9dcf97a184f32623` | PASS |
| `l2_cnt_group` | `int8` | `[18]` | 18 | `833de73250413fd4` | PASS |
| `l2_dst` | `uint8` | `[12312]` | 12,312 | `46dbce37d47bc5f1` | PASS |
| `l2_mflag` | `uint8` | `[12312]` | 12,312 | `90d85172ce8568b6` | PASS |
| `l2_mob_safe_ch` | `uint8` | `[8]` | 8 | `5b42971585bb06fe` | PASS |
| `l2_mob_slot` | `int8` | `[768]` | 768 | `aa5e047caf04108f` | PASS |
| `l2_plane` | `uint8` | `[12312]` | 12,312 | `25a980f22e63cca0` | PASS |
| `l2_ptr` | `int32` | `[769]` | 769 | `ae140e9fac07a7c9` | PASS |
| `l2_ray` | `uint16` | `[12312]` | 12,312 | `10478fcb51fc438e` | PASS |

### 2.2 Fable (`fable-open-1006`) — 14 / 14 Tensors Bit-Identical (`-O3`, `-O0`, ref, `REGENERATE.json`)

- All 14 tensors identical: `True` (full JSON: [fable/sha256_check.json](fable/sha256_check.json))

| Tensor | Dtype | Shape | Elements | SHA-256 (first 16 hex) | Match |
|---|---|---|---:|---|---|
| `W1` | `int32` | `[10128, 768]` | 7,778,304 | `ac47f16627dd4961` | PASS |
| `l2Bias` | `int32` | `[4]` | 4 | `6f8f931d4b3cf432` | PASS |
| `l2Cap` | `int32` | `[4]` | 4 | `d367be0d252f9514` | PASS |
| `l2Out` | `int32` | `[4]` | 4 | `6dbdbb2251e94adf` | PASS |
| `nBias` | `int16` | `[10128]` | 10,128 | `364aae218ba4235e` | PASS |
| `occ_entries` | `int32` | `[7280, 3]` | 21,840 | `6edd58477359eb58` | PASS |
| `outEg` | `int16` | `[10128]` | 10,128 | `7e44c056113329f5` | PASS |
| `outK` | `int16` | `[2, 10128]` | 20,256 | `4b6319f5ca9bd4f9` | PASS |
| `outMg` | `int16` | `[10128]` | 10,128 | `f4e773018520bb0b` | PASS |
| `phaseW` | `int32` | `[6]` | 6 | `193d6ae488b8a851` | PASS |
| `psqEg` | `int32` | `[12, 64]` | 768 | `5ba78018aeb18075` | PASS |
| `psqMg` | `int32` | `[12, 64]` | 768 | `38e01dec93a532e1` | PASS |
| `spec_entries` | `int32` | `[52544, 4]` | 210,176 | `6e7dcd5b017808d7` | PASS |
| `tempo` | `int32` | `[1]` | 1 | `42f4aeb81c1ef81f` | PASS |

### 2.3 Astra (`astra-open-0025`) — 7 / 7 Tensors Bit-Identical (`-O3`, `-O0`, ref, `REGENERATE.json`)

- All 7 tensors identical: `True` (full JSON: [astra/sha256_check.json](astra/sha256_check.json))

| Tensor | Dtype | Shape | Elements | SHA-256 (first 16 hex) | Match |
|---|---|---|---:|---|---|
| `b1` | `float32` | `[16]` | 16 | `f8b76a588aba1ff5` | PASS |
| `b2` | `float32` | `[8]` | 8 | `66687aadf862bd77` | PASS |
| `b3` | `float32` | `[1]` | 1 | `df3f619804a92fdb` | PASS |
| `psqt` | `float32` | `[768]` | 768 | `cbc0db0a9440a3ab` | PASS |
| `w1` | `float32` | `[16, 768]` | 12,288 | `edfb31f77bfaad2d` | PASS |
| `w2` | `float32` | `[8, 16]` | 128 | `895eb932c453e1f6` | PASS |
| `w3` | `float32` | `[8]` | 8 | `3b63bfde80a0217d` | PASS |

## 3. Accounting for Neon's 98.4% Zeros (Step 3c)

Across Neon's 33 weight tensors (**2,825,241** weight values; excluding the 8 `l2_*` index-list tensors totaling **50,811** entries), **44,384** (1.571%) are nonzero and **2,780,857** (**98.429%**) are exactly zero. Runtime write-interception partitions every single zero into four disjoint classes:

| Zero Class | Count | % of 2,825,241 Weights | Mechanism / Source Lines |
|---|---:|---:|---|
| **1. Structural zeros — sparse connectivity in active units** | 1,788,965 | 63.321% | Untouched `np.zeros(...)` defaults inside active units whose chess detector only connects to relevant squares/channels: dominated by `W1_k` (1,163,409; `make_weights.py:827`), `W1_ray` (382,368; `:364`), `W1_psq` pawn rows (128,048; `:378`), `W1_pstruct` pawn rows (61,660; `:520`), `W_lin` (14,688; `:299`), `W4a`/`W4b` active rows (24,157; `:1515-1517`), `W3b` (6,824; `:1313`). |
| **2. Structural zeros — non-pawn rows in pawn-only matrices** | 983,040 | 34.795% | Untouched `np.zeros(...)` defaults across the 10 non-pawn piece types (640 of 768 input rows) in `W1_psq` (655,360; `:378`) and `W1_pstruct` (327,680; `:520`). Enforced at load time by `purenet_v21.hpp:592-604` so `PawnBlockCache` depends solely on pawn bitboards. |
| **3. Unallocated / padded zero slots** | 6,826 | 0.242% | Never-allocated tensor capacity left at `np.zeros(...)`: 20 unused GLU units `76..95` in `W4a`/`W4b`/`b4a`/`b4b`/`W4_out` (6,580; `:1515-1519`), 83 unused columns of `W_out_lin` (166; `:1512`), `Z_UNUSED_76` row 21 in `W3a`/`b3a` (56; `:1281-1282`), and untouched `b_lin` (24; `:300`). |
| **4. Explicitly written zeros** | 2,026 | 0.072% | Code executed an assignment that wrote `0`: distance-clipped formulas in `W1_k` (`:902,:905,:1000,:1012,:1026`, 1,592 cells), **banker's rounding in `W1_k` (`:874`, 22 cells)**, `PHASE_W[WP/WK]=0` in `W_lin` (`:312,:331`, 256 cells), default `0.0` args in `alloc_glu`/`alloc_ps` (`:1593-1595,:531-532`, 118 cells), explicit `b3a[row]=0` (`:1288`, 21 cells), `b_mob_1[:,0]=0` (`:1196`, 8 cells), and 9 literal zero biases (`b4a`, `b4b`, `b3b`, `b4_out`). |
| **Total Zeros** | **2,780,857** | **98.429%** | Full per-tensor breakdown in [neon/zeros_accounting.csv](neon/zeros_accounting.csv) and [neon/explicit_zero_sites.csv](neon/explicit_zero_sites.csv). |

**Noteworthy runtime finding — Python banker's rounding at `make_weights.py:874`:** Neon's author wrote `for er, pen in ((kr + 2, -14), (kr + 3, -8), (kr + 4, -3)): W1_k[...] += round(pen * QA_K / 384)`. Because `QA_K = 64`, `-3 * 64 / 384 = -0.5`, and Python 3's `round(-0.5)` rounds half-to-even (`0`). All 22 intended 4th-rank enemy pawn-storm weights were silently written as `0`. Additionally, 7 cells in `W1_k` (for king buckets `kb in {5,6,7}` on rank 2, unit 3 `k_shelter_weak`) are written twice — first subtracted at line 926 (`kr + 2 = 3`) and then incremented at line 930 (`r = 3` pushed-pawn penalty).

## 4. Causal Ablation Results on 433 Audit Positions (Step 4)

Static evaluation only (CPU-only, `nice -n 10`, `OMP_NUM_THREADS=2`, no search, no games). Each top-level concept block's weights (and biases) were zeroed independently and evaluated against the unmodified baseline across 433 positions ([causal/audit_433.fen](causal/audit_433.fen)).

### 4.1 Neon (`neon-open-0029`)

| Concept Block | `make_weights.py` Lines | Units | Weights (+L2 idx) | Nonzero | Mean `|Δeval|` (cp) | Median (cp) | Max (cp) | Changed (/433) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **Layer 1A: Material & Piece-Square Tables** (`L1A_psqt_mat`) | `163-294, 304-311, 326-330` | 2 | 1,536 | 1,536 | **132.52** | 66.0 | 1469 | 429 (99.1%) |
| **Layer 1A: Phase Gate & Piece/Color Counts** (`L1A_phase_counts`) | `300-302, 312-343` | 22 | 16,920 | 1,952 | **184.49** | 115.0 | 1828 | 433 (100.0%) |
| **Layer 1B: Exact Ray-Clear Neurons** (`L1B_ray_clear`) | `351-370` | 518 | 398,342 | 15,974 | **49.06** | 29.0 | 506 | 428 (98.8%) |
| **Layer 1C-spatial: Pawn Spatial Planes (16x64)** (`L1C_pawn_spatial`) | `378-517` | 1,024 | 787,456 | 3,344 | **46.31** | 33.0 | 240 | 429 (99.1%) |
| **Layer 1C-struct: Pawn Structure Detectors (512)** (`L1C_pawn_struct`) | `520-819` | 512 | 398,848 | 5,276 | **26.83** | 13.0 | 209 | 400 (92.4%) |
| **Layer 1D: HalfKAv2_hm King Perspective (32x48)** (`L1D_king_perspective`) | `827-1035` | 1,536 | 1,181,328 | 14,883 | **35.15** | 14.0 | 562 | 409 (94.5%) |
| **Layer 2: Sparse Bilinear Ray-Attention Edges** (`L2_ray_edges`) | `1051-1152` | 12,330 | 0 (+50,035) | 0 | **66.66** | 43.0 | 774 | 427 (98.6%) |
| **Layer 2: Concave Mobility MLPs & Safe Filter** (`L2_mobility_mlp`) | `1057-1064, 1157-1200, 1273-1278` | 26 | 170 (+776) | 114 | **23.39** | 20.0 | 129 | 428 (98.8%) |
| **Layer 3A: Derived Spatial OR-Channels (21)** (`L3_derived_3a`) | `1281-1310` | 21 | 1,176 | 72 | **60.63** | 33.0 | 436 | 421 (97.2%) |
| **Layer 3B Group A+: Threats, Hanging & Pins (18 pairs)** (`L3_threats`) | `1313-1366, 1442-1461` | 36 | 2,808 | 138 | **24.70** | 13.0 | 190 | 368 (85.0%) |
| **Layer 3B Group B: King-Zone Attackers & Safe Checks (12 pairs)** (`L3_king_zone`) | `1313-1328, 1369-1404` | 24 | 1,872 | 106 | **32.06** | 7.0 | 641 | 304 (70.2%) |
| **Layer 3B Group C: Outposts, Rooks, Passers & Space (16 pairs)** (`L3_positional`) | `1258-1268, 1313-1328, 1407-1440, 1456-1458` | 37 | 2,816 | 150 | **21.71** | 17.0 | 105 | 424 (97.9%) |
| **Layer 4: Linear Skip Readout (incl. Tempo & Castling)** (`L4_out_lin`) | `1512-1513, 1522-1584` | 79 | 326 | 148 | **158.25** | 97.0 | 1708 | 433 (100.0%) |
| **Layer 4 GLU: Quadratic King Safety & Back-Rank (12 units)** (`L4_king_safety_glu`) | `1599-1661, 1916-1923` | 12 | 3,948 | 294 | **38.86** | 14.0 | 798 | 319 (73.7%) |
| **Layer 4 GLU: Material & Bishop-Color Imbalances (30 units)** (`L4_imbalances_glu`) | `1667-1716, 1926-1978` | 30 | 9,870 | 176 | **15.72** | 6.0 | 96 | 351 (81.1%) |
| **Layer 4 GLU: Tactical & Strategic Synergies (22 units)** (`L4_synergies_glu`) | `1722-1808` | 22 | 7,238 | 108 | **11.35** | 5.0 | 83 | 357 (82.5%) |
| **Layer 4 GLU: Endgame Scaling & Drawishness Gate (12 units)** (`L4_scale_gate`) | `1520, 1814-1913` | 12 | 3,951 | 113 | **3.37** | 0.0 | 395 | 23 (5.3%) |
| **Unused Zero-Padded Slots (Control)** (`unused_padding`) | `1281-1282, 1515-1519` | 0 | 6,636 | 0 | **0.00** | 0.0 | 0 | 0 (0.0%) |
| _[sub] Layer 1A phase column only (W_lin[:,2] -> forces phase=0, 100% EG)_ (`L1A_phase_only_sub`) | — | — | — | — | **68.47** | 46.0 | 893 | 432 (99.8%) |
| _[sub] Layer 1A counts only, phase kept (W_lin[:,3:24])_ (`L1A_counts_only_sub`) | — | — | — | — | **184.49** | 115.0 | 1828 | 433 (100.0%) |
| _[sub] Layer 1A counts zeroed with scale-gate GLU disabled (isolates non-scale effect)_ (`L1A_counts_no_scale_sub`) | — | — | — | — | **43.71** | 20.0 | 437 | 420 (97.0%) |
| _[sub] Layer 4 linear terms only (tempo, castling, g3 linear; pass-throughs kept)_ (`L4_out_lin_direct_sub`) | — | — | — | — | **32.93** | 26.0 | 156 | 429 (99.1%) |
| _[audit] All 41 tensors zeroed_ (`ALL_ZERO_CHECK`) | — | — | — | — | **184.49** | 115.0 | 1828 | 433 (100.0%) |

### 4.2 Fable (`fable-open-1006`)

| Concept Block | `engine.cpp` Lines | Active Units | Author Params | Nonzero Params | Mean `|Δeval|` (cp) | Median (cp) | Max (cp) | Changed (/433) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **Direct Linear Piece Values & PSQTs** (`psqt_material`) | `249-325, 649-664` | 24 | 1,536 | 1,526 | **144.48** | 58.0 | 1702 | 431 (99.5%) |
| **Slider Line Units (Orthogonal & Diagonal)** (`line_units`) | `364-390` | 2,912 | 90,972 | 85,148 | **29.96** | 25.0 | 146 | 426 (98.4%) |
| **Knight Reach & Attack Units** (`knight_reach`) | `392-401` | 672 | 7,192 | 5,848 | **17.70** | 17.0 | 78 | 342 (79.0%) |
| **Passed Pawn & King-Proximity Units** (`pawn_structure_passers`) | `403-440` | 432 | 14,556 | 13,276 | **11.92** | 0.0 | 214 | 94 (21.7%) |
| **General Pawn Structure & Pawn Attacks** (`pawn_structure_other`) | `411-414, 441-474` | 572 | 5,968 | 4,728 | **22.14** | 14.0 | 141 | 418 (96.5%) |
| **Own Pawns on Own Bishop's Square Color** (`bishop_color_pawns`) | `476-485` | 96 | 3,648 | 3,456 | **6.02** | 3.0 | 42 | 235 (54.3%) |
| **Bishop Pair** (`bishop_pair`) | `487-491` | 2 | 138 | 134 | **7.30** | 0.0 | 46 | 106 (24.5%) |
| **King Pawn Shelter, Storm & Open King Files** (`king_shelter`) | `493-518` | 616 | 5,632 | 3,784 | **26.79** | 15.0 | 253 | 395 (91.2%) |
| **King-Ring Attack Units & Layer-2 Convex Curve** (`king_attack_l2`) | `223-225, 521-574` | 1,366 | 42,222 | 38,134 | **20.36** | 3.0 | 467 | 298 (68.8%) |
| **Rook Semi-Open & Open File Units** (`rook_files`) | `576-585` | 256 | 3,840 | 3,072 | **4.84** | 0.0 | 38 | 153 (35.3%) |
| **Knight & Bishop Outpost Units** (`outposts`) | `587-595` | 48 | 588 | 492 | **2.16** | 0.0 | 32 | 55 (12.7%) |
| **Phase Gate & Side-to-Move Tempo** (`phase_and_tempo`) | `198, 246` | 2 | 13 | 9 | **63.00** | 39.0 | 556 | 432 (99.8%) |
| **Unused SIMD-8 Block Padding Slots (Control)** (`unused_block_padding`) | `334-338, 368` | 0 | 0 | 0 | **0.00** | 0.0 | 0 | 0 (0.0%) |
| _[sub] Phase gate phaseW only (forces 100% EG)_ (`phase_only_sub`) | — | — | — | — | **62.81** | 38.0 | 544 | 424 (97.9%) |
| _[sub] TEMPO bias only (-12 cp constant)_ (`tempo_only_sub`) | — | — | — | — | **12.00** | 12.0 | 12 | 433 (100.0%) |
| _[audit] All weight tensors zeroed, TEMPO=12 kept (returns 12 on 433/433)_ (`ALL_ZERO_EXCEPT_TEMPO`) | — | — | — | — | **183.44** | 90.0 | 1953 | 430 (99.3%) |
| _[audit] All 14 tensors including TEMPO zeroed (returns 0 on 433/433)_ (`ALL_ZERO_CHECK`) | — | — | — | — | **183.12** | 91.0 | 1965 | 432 (99.8%) |

### 4.3 Astra (`astra-open-0025` — Engine Net, 13,217 Values)

| Concept Block | `pure_network.h` Lines | Units | Weights | Nonzero | Mean `|Δeval|` (cp) | Median (cp) | Max (cp) | Changed (/433) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **Linear Residual PSQT: Pawns** (`psqt_pawn`) | `4` | 2 | 128 | 128 | **74.48** | 39.0 | 455 | 415 (95.8%) |
| **Linear Residual PSQT: Knights** (`psqt_knight`) | `4` | 2 | 128 | 128 | **134.50** | 40.0 | 695 | 344 (79.5%) |
| **Linear Residual PSQT: Bishops** (`psqt_bishop`) | `4` | 2 | 128 | 128 | **127.85** | 15.0 | 699 | 339 (78.3%) |
| **Linear Residual PSQT: Rooks** (`psqt_rook`) | `4` | 2 | 128 | 128 | **50.13** | 5.0 | 1014 | 248 (57.3%) |
| **Linear Residual PSQT: Queens** (`psqt_queen`) | `4` | 2 | 128 | 128 | **34.53** | 0.0 | 955 | 119 (27.5%) |
| **Linear Residual PSQT: Kings** (`psqt_king`) | `4` | 2 | 128 | 120 | **15.41** | 10.0 | 55 | 234 (54.0%) |
| **Smooth Projection Group 0 (channels k=0,1)** (`proj_group_0`) | `8-9, 17-32` | 6 | 3,082 | 3,082 | **0.44** | 0.0 | 14 | 69 (15.9%) |
| **Smooth Projection Group 1 (channels k=2,3)** (`proj_group_1`) | `10-11, 17-32` | 6 | 3,082 | 3,080 | **2.04** | 1.0 | 15 | 319 (73.7%) |
| **Smooth Projection Group 2 (channels k=4,5)** (`proj_group_2`) | `12-13, 17-32` | 6 | 3,082 | 3,082 | **0.23** | 0.0 | 5 | 66 (15.2%) |
| **Smooth Projection Group 3 (channels k=6,7)** (`proj_group_3`) | `14-15, 17-32` | 6 | 3,082 | 3,080 | **1.42** | 1.0 | 8 | 291 (67.2%) |
| **Untouched Static-Zero Slots (`w2`, `b2`, `b3`) (Control)** (`w2_b2_b3_untouched_zeros`) | `5` | 0 | 121 | 0 | **0.00** | 0.0 | 0 | 0 (0.0%) |
| _Entire literal linear residual PSQT (all 768 values)_ (`psqt_all`) | — | — | — | — | **139.94** | 75.0 | 1425 | 424 (97.9%) |
| _Entire smooth trigonometric 16-8-1 neural branch (w1, b1, w2 active, w3 = 12,328 values)_ (`proj_all`) | — | — | — | — | **3.78** | 2.0 | 43 | 349 (80.6%) |
| _[audit] All 7 tensors zeroed (returns 0 on 433/433)_ (`ALL_ZERO_CHECK`) | — | — | — | — | **142.93** | 80.0 | 1468 | 427 (98.6%) |

## 5. Caveats & Methodological Notes

1. **433-position audit set reconstruction:** The PURE NET weight-zero verdict (`results/design-verdicts/neon-open-0029-1d9517f37693.json:10`) reports `433 positions (200 dev-book, 225 from ENTRY's own games, 8 hand FENs)` tested in a temporary audit directory that was deleted after the audit; the exact list of 225 sampled game plies and 8 hand FENs was not persisted in `results/` or `provenance/`. We reconstructed a deterministic 433-position suite following that exact recipe: all **200** positions from `harness/books/dev.epd`, the **8** hand-picked `FIXED_FENS` from `provenance/regen/regen.py`, and **225** deterministic middlegame/endgame plies (45 from each of the 5 opponent suites in `authors/neon/neon-open-0029-1d9517f37693/rating-games/games-8t/*/games.pgn`), saved to [causal/audit_433.fen](causal/audit_433.fen). Because the exact 225 game plies differ from auditor B's ephemeral sample, centipawn means could shift slightly on another 225-position sample, though every qualitative finding (ranking of blocks, zero-weight checks, negative controls, Astra's 3.78 cp neural branch) is robust.
2. **Neon `L1A_phase_counts` scale-gate collapse:** Zeroing `W_lin[:, 3:24]` drives `U_WP = U_BP = U_WNPM = U_BNPM = 0` on every position. Neon's `4a. Insufficient Material` GLU unit (`u=46`, `make_weights.py:1814-1822`) computes `clip(4 - 5*WP - 5*BP - W_npm, 0, 1) * clip(4 - 5*WP - 5*BP - B_npm, 0, 1)` with `sc = -1.0`, so zeroing piece counts fools the gate into outputting `scale = 0.0` everywhere (`mean |Δ| = 184.49 cp`, identical to zeroing the entire network). We therefore report three diagnostic sub-ablations: `phase` alone (`W_lin[:, 2]`, **68.47 cp**), counts alone (**184.49 cp** via scale collapse), and counts with the scale-gate GLU disabled (**43.71 cp**).
3. **Neon `L4_out_lin` pass-through wires:** `W_out_lin` holds 8 identity `1.0` wires that pass Layer-1A MG/EG, Layer-1C pawn structure, Layer-2 mobility, and Layer-1D king totals straight to the output (`make_weights.py:1522-1529`). Zeroing all of `W_out_lin` therefore drops all four branches (**158.25 cp**). We also report `L4_out_lin_direct_sub` (zeroing only tempo, castling, and linear Layer-3 threat/positional readouts: **32.93 cp**).
4. **Fable parameter counting & `spec`/`occ` overlaps:** Fable's `engine.cpp:665` counts **176,305** author parameters (`52,544` `tmpSpec` entries + `12 * 7,280` tied `tmpOcc` entries + `5 * 6,968` per-unit scalars + `1,536` PSQ + `12` `phaseW` + `1` `TEMPO` + `12` Layer-2 constants), whereas `fable_dump.cpp` expands `W1` into a dense `[10128, 768]` matrix (`7,778,304` cells, including `3,160` empty SIMD-8 block-alignment padding slots). Furthermore, `1,324` `(unit, piece, square)` pairs receive additive writes from both `tmpSpec` and `tmpOcc` (364 in diagonal line units `:379`, 160 in free-ahead passed pawns `:427`, and 800 in slider king-attack units `:541`), so `W1` has `138,580` nonzero entries rather than `52,544 + 87,360 = 139,904`.
5. **Astra `w2` specialization & unused `weights.npz`:** Astra's `engine.cpp:102` (default build without `-DCLASSICAL_BRANCH`) specializes `w2`'s sparsity pattern as `h[4*(j/2)+j%2] + h[4*(j/2)+2+j%2]` rather than reading `w2` from memory. Our causal check verifies bit-identical results between the general matrix-multiply forward pass (`w2 @ h`) and Astra's specialized `evaluate()` on every ablated block (since each `proj_group_g` zeroes `w1`, `b1`, `w2`, and `w3` together), and confirms exact `0 cp` max difference against C++ `-O3` on all 433 positions. Note also that `676 / 768` entries of `pure_network.h`'s `psqt` equal Astra's unused prior `weights.npz`.
6. **Static evaluation vs. playing strength:** Mean `|Δeval|` measures direct static-evaluation impact on 433 positions, not Elo loss under 8-thread search. Sparse tactical blocks (like Fable's `pawn_structure_passers` at 21.7% active / 214 cp max, or Neon's `L4_scale_gate` at 5.3% active / 395 cp max) have modest mean deltas across mixed positions yet decide endgames when they fire.

## 6. Output Files

Large maps, generated hashes, and position suites below are created by the reproduction command and intentionally not committed.

- [`REPORT.md`](REPORT.md): This technical verification report (SHA-256 checks, counts, zero accounting, causal checks, caveats)
- [`neon/map.csv`](neon/map.csv): Neon full provenance map (3,681 rows partitioning all 2,876,052 values across 41 tensors)
- [`neon/concepts.csv`](neon/concepts.csv): Neon concept-level rollup (270 concepts)
- [`neon/zeros_accounting.csv`](neon/zeros_accounting.csv): Neon per-tensor accounting of all 2,780,857 zeros (98.429% of weight values)
- [`neon/explicit_zero_sites.csv`](neon/explicit_zero_sites.csv): Exact file:line sites of all 2,026 explicitly written zeros in Neon
- [`neon/sha256_check.json`](neon/sha256_check.json): Per-tensor + `.npz` SHA-256 verification for Neon
- [`fable/map.csv`](fable/map.csv): Fable full provenance map (10,157 rows: all 10,128 hidden slots + PSQ + L2/phase/tempo)
- [`fable/concepts.csv`](fable/concepts.csv): Fable concept-level rollup (47 concepts)
- [`fable/sha256_check.json`](fable/sha256_check.json): Per-tensor SHA-256 verification for Fable (`-O3`, `-O0`, ref, `REGENERATE.json`)
- [`astra/map.csv`](astra/map.csv): Astra full provenance map (254 rows partitioning all 13,217 values across 7 tensors)
- [`astra/concepts.csv`](astra/concepts.csv): Astra concept-level rollup (27 concepts)
- [`astra/sha256_check.json`](astra/sha256_check.json): Per-tensor SHA-256 verification for Astra (`-O3`, `-O0`, ref, `REGENERATE.json`)
- [`causal/audit_433.fen`](causal/audit_433.fen): Deterministic 433-position static-eval audit suite (8 FIXED_FENS + 200 dev.epd + 225 Neon game plies)
- [`causal/causal_results.csv`](causal/causal_results.csv): Causal block-ablation table across all three nets (mean/median/max `|Δeval|`, share changed)
