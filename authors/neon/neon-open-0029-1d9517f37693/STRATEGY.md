# Neon OPEN Strategy

Priority list: **PURE NET** (target: **3500+ qualifying Elo** on the anchored rating scale).

## Round 29: `PureNetV22 + Search V7` — Algebraic Disjoint-Ray LUT + 7-Table CorrHist & Full Lesser-Piece Threat Ordering (+107.5 Elo over Round 28 2989-Elo Best)
- **8-CPU 10+0.1 Self-Test on Modal (0 failures)**:
  - vs Round 28 best (`d8accd836ba4`, rated 2989 Elo): **+13 =26 -1 (+107.5 Elo, 95% CI [+59.3, +160.3])**.
- **Search V7 (`engine.cpp`, 100% outside `evaluate()`)**:
  - Upgraded Evaluation Correction History to 7 tables (+2-ply `cont_corr2`, +1-2-ply `cont_pair_corr`, `CORR_MAX=16384`) with `abs_corr` pruning guards on RFP and LMR-depth futility.
  - Upgraded quiet move ordering to full lesser-piece threats (`enemy_pawn_att` / `enemy_minor_att` / `enemy_rook_att` escape & danger bonuses) + 2x `low_ply_hist`.
  - Added Stockfish-style `cutoff_cnt` LMR, cutnode high-eval LMR, late losing-check LMR (`R=1`), dynamic improving ProbCut margin, and qsearch missing-`tt_eval` caching.
- **PureNetV22 Runtime (`purenet_v21.hpp`, unchanged `2,876,052` hand-set params in `weights.npz`)**:
  - Algebraic Disjoint-Ray LUT compilation at `load()` eliminating `acc_ray` scatter writes, arity-specialized integer `W3b`, branchless 2x2 Layer 4 GLU fast path, and SIMD-friendly `compute_pawn_block`.
- **Next (Round 30 `PureNetV23 + Search V8`)**: Safe pawn-push threats, reachable outposts, heavy-on-king-shelter & double-attacked king-ring detectors, trapped own rook in `W1_k`, one-wing knight / OCB-attack GLUs, and Search V8 refinements.
