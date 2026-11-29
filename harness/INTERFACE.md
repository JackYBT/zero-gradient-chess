# Handwritten-weights chess: interface v1

Status: aligned with the written design of 2026-11-28. Changes are appended to the change
log at the bottom.

This file is the contract between the three build roles.

- The build role owns the environment, the locked forward pass, the weight file format, the fixed
  search, the match runner and the Elo calculation (package `hwchess/`).
- The controls role produces weight files in this format (zero, random, material-only,
  gradient-trained) and evaluates them with the same runner.
- The transport role exposes weight read/write, activation inspection and dev games to the
  authoring model, by calling the Python API in section 7. The authoring model gets no shell
  and no Python.

## 1. Environment

- Python 3.12 virtual environment at `.venv/` in the repository root.
- `chess==1.11.2` (python-chess) and `numpy`. Nothing else is needed at play time.
- Stockfish 19 from Homebrew, found on `PATH` as `stockfish`. It supports `UCI_LimitStrength`
  with `UCI_Elo` from 1320 to 3190.
- Every process sets `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `VECLIB_MAXIMUM_THREADS=1`
  and runs at nice 10. `hwchess` sets the thread variables itself on import.
- Thread budget: 4 numerical threads in total. Split until further notice: build 2, controls 2.
  Dev games run by the transport count against the build share; ask before running both at once.

## 2. Input features (locked file: `hwchess/features.py`)

The input is 768 binary piece-square features, seen from the side to move.

- `feature = channel * 64 + square`.
- Channels 0 to 5 are the side to move's pawn, knight, bishop, rook, queen, king.
  Channels 6 to 11 are the opponent's pawn, knight, bishop, rook, queen, king.
- `square` is 0 to 63 with a1 = 0, b1 = 1, ..., h8 = 63 when White is to move.
  When Black is to move the board is mirrored vertically (`square ^ 56`), so the side to move
  always plays "up the board" and its back rank is squares 0 to 7.
- Nothing else is an input. There are no castling, en passant, move counter or check features,
  and no computed features such as mobility or attack maps.

`features.active_features(board) -> list[int]` returns the sorted active indices (at most 32).
`features.describe(index) -> str` returns a name such as `own_knight@f3` or `opp_pawn@e5`
(squares are named in the mirrored, side-to-move frame).

## 3. Network `hwchess-net-v1`

A small MLP on the 768 inputs plus a direct linear piece-square term. The author chooses the
hidden widths `hidden_dims = [d_1, ..., d_L]`:

- 1 to 3 hidden layers, every width at least 1;
- at most 100,000 `float32` parameters in total, including `psqt`.

| Tensor | Shape | Role |
|---|---|---|
| `psqt` | (768,) | direct linear piece-square term |
| `w1`, `b1` | (d_1, 768), (d_1,) | input to hidden layer 1 |
| `wk`, `bk` for k = 2..L | (d_k, d_{k-1}), (d_k,) | hidden layer k-1 to hidden layer k |
| `w{L+1}`, `b{L+1}` | (d_L,), (1,) | last hidden layer to output, output bias |

Forward pass, with `x` the 768-vector of zeros and ones and `clip01(z) = min(max(z, 0), 1)`:

```
h_0  = x
h_k  = clip01(w_k @ h_{k-1} + b_k)            for k = 1..L
eval = psqt @ x + w_{L+1} @ h_L + b_{L+1}[0]  # scalar
```

`eval` is the evaluation of the position for the side to move. The convention is centipawns
(a pawn is about 100), but only the ordering and the scale relative to the mate score matter.

| Example | `hidden_dims` | Parameters |
|---|---|---:|
| First version of the spec (`hwchess-net-v0`) | [16, 8] | 13,217 |
| Medium, two layers | [64, 16] | 51,041 |
| Large, two layers | [120, 32] | 96,953 |
| Three layers | [96, 32, 16] | 78,241 |

The locked reference implementation is `hwchess/net.py`. It computes in `float64` from the
`float32` weights, and it computes `w1 @ x` and `psqt @ x` as sums over the active columns in
ascending feature order. Any other implementation must agree within 1e-6.

A linear piece-square evaluator (for example material only) needs only `psqt`. Every result
table reports each handwritten net together with its "hidden layers zeroed" ablation
(`w{L+1} = 0`, written by `tools/ablate_hidden.py`), so the contribution of the hidden layers
is always visible.

## 4. Weight file format

One uncompressed NumPy `.npz` file (`numpy.savez`, no pickle).

- A zero-dimensional string array `spec`.
  - `hwchess-net-v1`: an `int32` array `hidden_dims` plus the tensors of section 3.
  - `hwchess-net-v0`: no `hidden_dims`; the tensors must have hidden widths [16, 8].
- Every tensor is `float32` with the shape of section 3.
- Every value is finite and has absolute value at most 1e6.

`net.load_weights(path)` accepts both specs, validates all of this and raises
`WeightFormatError` otherwise. `net.save_weights(path, weights)` writes the canonical form:
the v0 layout for hidden widths [16, 8] and the v1 layout for every other shape.
`net.zero_weights(hidden_dims=(16, 8))` returns the all-zero starting point for authoring.
`net.hidden_dims_of(weights)`, `net.shapes_for(hidden_dims)` and
`net.parameter_count(hidden_dims)` describe a shape.
`net.weights_sha256(weights)` is the identity of a net and is recorded in every game log.
Nets with hidden widths [16, 8] hash exactly as they did under `hwchess-net-v0`.

## 5. Arm A: move choice with no search (locked file: `hwchess/players.py`)

For every legal move, in ascending order of its UCI string:

1. Play the move on a copy of the board.
2. Evaluate the resulting position with the net. That value is from the opponent's point of
   view, so the move's score is its negation.

The move with the highest score is played. Ties go to the first move in UCI order.
There is no lookahead beyond this single step, no mate or draw detection, no opening book and
no randomness. A zero net therefore always plays the first legal move in UCI order.

## 6. Arm B: fixed shallow search (locked file: `hwchess/search.py`)

The same search is used for every net and every control. Only the weight file differs.

- Negamax alpha-beta to a fixed depth of 2 plies, full window at the root.
- At depth 0, a quiescence search over captures and promotions with a stand-pat evaluation,
  limited to 8 further plies. A side in check searches all its evasions instead.
- Leaf value: the net's `eval`, clipped to plus or minus 50,000.
- Game rules inside the search: checkmate scores `-(100000 - ply)` for the mated side.
  In the fixed-depth plies, stalemate, insufficient material, the fifty-move rule and a
  third repetition score 0. The quiescence plies detect checkmate only.
- Move ordering: captures and promotions first, most valuable victim then least valuable
  attacker, then the remaining moves, all within ascending UCI order.
  The root keeps the first move that reaches the best score.
- No transposition table, no extensions, no pruning besides alpha-beta, no clock, no
  randomness. The search is deterministic.

The victim and attacker ranks used for ordering (P, N, B, R, Q, K = 1 to 6) change only the
speed and the tie-break among equal scores, never the minimax value.

## 7. Python API for the transport and the controls

```python
from hwchess import features, net
from hwchess.players import PolicyPlayer, SearchPlayer   # Arm A, Arm B
from hwchess.match import MatchConfig, run_match
from hwchess.elo import elo_vs_anchor, combined_elo

weights = net.zero_weights()                 # dict[str, np.ndarray]
weights["psqt"][features.index(channel=1, square=chess.F3)] = 320.0
net.validate(weights)
net.save_weights("authoring/current.npz", weights)

trace = net.forward_trace(weights, chess.Board(fen))
# trace.active (list[int]); trace.pre and trace.post (one array per hidden layer, before and
# after the clip); trace.psqt_term, trace.hidden_term, trace.eval.
# trace.h1_pre, trace.h1, trace.h2_pre and trace.h2 remain as shortcuts for the first two layers.

wider = net.zero_weights(hidden_dims=(64, 16))   # any shape allowed by section 3

summary = run_match(MatchConfig(
    weights_path="authoring/current.npz",
    arm="B",                     # "A" or "B"
    opponent="sf:1320",          # Stockfish at UCI_Elo 1320; see section 8
    openings="books/dev.epd",
    pairs=10,                    # 10 openings, 20 games, seats swapped
    workers=2,
    out_dir="runs/dev-0001",
))
# summary.wins, summary.draws, summary.losses, summary.score, summary.elo_diff,
# summary.elo_ci95, summary.pgn_path, summary.games_path
```

The same runner is available as a command:

```
.venv/bin/python -m hwchess.match --weights W.npz --arm B --opponent sf:1320 \
    --openings books/dev.epd --pairs 10 --workers 2 --out runs/NAME
```

`run_match` is safe to call from several processes as long as each uses its own `out_dir`.

## 8. Opponents

`sf:<elo>` is Stockfish 19 with `Threads=1`, `Hash=16`, `UCI_LimitStrength=true`,
`UCI_Elo=<elo>`, searching a fixed 10,000 nodes per move.

A node limit is used instead of a clock so that results do not depend on how busy the machine
is. Stockfish's strength limiter picks its move at a shallow depth that depends on the Elo
setting, so the label holds as long as the node budget reaches that depth. This is checked,
not assumed: a calibration ladder of Stockfish levels against each other at the same node
limit is part of the harness (`tools/calibrate_ladder.py`), and the measured spacing is
reported next to the labels.

`uci:<path>` runs any other UCI engine with the same per-move node limit (for the weak public
engines). `net:<weights.npz>:<arm>` plays another weight file. An engine spec may end in
`@<nodes>` to override the node limit, for example `sf:1320@50000`.

Weak reference players below Stockfish 1320, so that a net weaker than 1320 still gets a
measured rating rather than a bound:

- `random`: a uniformly random legal move.
- `greedy`: the move with the best material balance one step ahead, ties at random.
- `sfskill:<level>`: Stockfish with `Skill Level=<level>` and no Elo limit.
- `mix:<fraction>:<spec>`: a random legal move with that probability, otherwise `<spec>`'s
  move. `mix:0.5:sf:1320` and its neighbours fill the gap between `greedy` and `sf:1320`.

Random choices are seeded by opening and seat, so a rerun reproduces the same choices.
None of these players is an arm or a control. They only carry the Elo scale downward.

Stockfish's own strength limiter picks moves at random and cannot be seeded, so single games
against it are not reproducible move for move. The match statistics are.

## 9. Match protocol and logs

- Openings come from a standard public book (`8moves_v3` from the official Stockfish books
  repository). Frozen, seeded samples are kept in `books/`:
  - `dev.epd`, 200 openings: everything an author sees. Dev games inside a round, the
    rated match after each submission, and every lost-game PGN fed back.
  - `heldout.epd`, 1,000 openings (`eval.epd` openings 0 to 999): occasional checks of a
    model's best net on unseen openings. Their PGNs are never shown to authors.
  - `final.epd`, 200 openings (`eval.epd` openings 1000 to 1199, 400 games): reserved for the
    final confirmation of each model's best entry. Nobody plays them before then.
  - `eval.epd`, 2,000 openings disjoint from `dev.epd`. Ladders and controls use its
    openings outside 1000 to 1199.
- Each opening is played twice against each opponent with seats swapped. The pair is the unit
  of analysis.
- A game ends by checkmate, stalemate, insufficient material, third repetition, the
  fifty-move rule, or at 400 plies (scored as a draw and labelled `max plies`).
  An illegal move or a crash by either side is a loss for that side and is counted separately.
- Each match directory holds `games.pgn` (cutechess-style headers: `Event`, `Round`, `White`,
  `Black`, `Result`, `FEN`, `SetUp`, `PlyCount`, `Termination`, plus `Opening`, `Pair`,
  `WeightsSha256`), `games.jsonl` (one record per game) and `summary.json`.

## 10. Elo and the 95 percent interval (`hwchess/elo.py`)

Every arm and every control is reported on one scale. The scale is fixed by the Stockfish
`UCI_Elo` labels. `tools/calibrate_ladder.py` plays each reference player against its
neighbours and fits all ratings together (`elo.fit_ratings`). `tools/rate.py` plays a net
against several rungs and fits the net together with the ladder, so the net's interval
includes the ladder's uncertainty (`elo.bootstrap_ratings`, resampling opening pairs).
The simpler single-opponent formulas below are what `run_match` reports for dev games.

```
.venv/bin/python -m tools.calibrate_ladder --rungs random greedy mix:0.5:sf:1320 sf:1320 sf:1500 \
    --pairs 100 --workers 2 --out runs/ladder
.venv/bin/python -m tools.rate --weights W.npz --arm B --opponents sf:1320 sf:1500 \
    --pairs 100 --workers 2 --ladder runs/ladder --out runs/rate-NAME
.venv/bin/python -m tools.scoreboard --roots runs/ladder runs/rate-NAME --out runs/scoreboard.json
.venv/bin/python -m tools.ablate_hidden W.npz W-no-hidden.npz
.venv/bin/python -m tools.adaptive_match --weights W.npz --arm B --openings books/dev.epd \
    --out runs/adaptive-NAME --min-games 100 --workers 2
```

The rated match after each submission is `hwchess.adaptive.run_adaptive`: batches of 10
opening pairs against the reference rung nearest the running estimate (Stockfish rungs every
100 Elo from 1320 to 3190, plus calibrated rungs below 1320 when a ladder file is given),
until at least 100 games are played. It returns the Elo, the interval, per-rung results and
the PGNs of the lost games.
`evaluate_submission(weights_path, out_dir, *, arm="B", previous_rating=None, min_games=100)`
wraps it for the authoring loop and returns a JSON-serializable dictionary with `book`,
`games`, `wins`, `draws`, `losses`, `estimate` and `lost_games`.
`hwchess.review.annotate_losses(pgns, max_games=5)` adds
full-strength Stockfish comments on the losing side's five costliest moves in each game
(about 12 seconds per game). `record_round` appends the round to the file the leaderboard
(`tools/leaderboard.py`) reads.

`tools/scoreboard.py` is the single source for a results table: it fits every finished
match under the given directories together and prints one row per player.

- Against one anchored opponent: the score fraction `s` over pairs gives
  `elo_diff = -400 * log10(1 / s - 1)`. The 95 percent interval comes from the standard error
  of the per-pair scores, mapped through the same formula. Reported Elo is the anchor's label
  plus the difference.
- Across several anchored opponents: one rating `R` is fitted by maximum likelihood under the
  logistic model `E = 1 / (1 + 10 ** ((R_opp - R) / 400))`, with a 95 percent percentile
  interval from 2,000 bootstrap resamples of opening pairs.
- A score of 0 or 100 percent against every opponent gives a one-sided bound, reported as such.

## 11. Two tracks

- FIXED: handwritten weights only, in the locked Arm A policy and Arm B search above. The
  author has tools to read and write weights and nothing else. Everything in sections 2 to 10
  describes this track.
- OPEN: anything except training. The author writes its own engine: any search, any
  evaluation, any size, any language. Section 12 is its contract.

Both tracks use the same opening books, the same reference ladder, the same Elo method and
the same final 400-game confirmation.

## 12. OPEN track contract

### What is forbidden

1. Training of any kind: gradient descent, optimizers, or any script that fits, tunes or
   searches weights or parameters automatically (Texel tuning, SPSA, hill climbing, evolution,
   regression on labels or games). Every number is chosen by the author.
2. Copied chess knowledge: other engines' code, trained nets, opening books, tablebases.
3. Calling any other engine at play time.

### A submission

A submission is one commit of the author's own git repository. At its root:

- `engine.json`, the manifest:

  ```json
  {
    "name": "example-engine",
    "command": ["./engine"],
    "build": ["make"],
    "language": "C",
    "search": "iterative deepening alpha-beta, transposition table, quiescence",
    "parameters": 13217,
    "max_threads": 1
  }
  ```

  `command` starts the engine from the submission directory. `build` is optional and runs
  once before the match, with no network. `parameters` counts every evaluation number the
  author chose (network weights, piece values, table entries). `max_threads` above 1 means the
  engine has a UCI `Threads` option and may enter the multi-CPU list (up to 8).
- Source code for everything. No prebuilt binaries: the harness builds from source, on macOS
  and on Linux, with a C and C++ compiler, `make`, Rust without external crates, and
  Python 3.12 with NumPy and python-chess.

### The engine

A UCI program. It must handle `uci`, `isready`, `ucinewgame`, `position startpos|fen ... moves
...`, `go wtime <ms> btime <ms> winc <ms> binc <ms>`, `stop` and `quit`, and answer `go` with
`bestmove <move>`. `info depth <d> nodes <n>` lines are optional; the harness records the
last depth of each move and reports the typical depth.

At play time the engine has no network, reads nothing outside its own directory, and starts
no other engine.

### Games

- One time control for every engine and every opponent: 10 seconds plus 0.1 seconds per
  move. Stockfish opponents play on the same clock with the same number of threads.
- Single thread for the 1-CPU list. The multi-CPU list gives both sides the same thread count.
- Running out of time (with a 50 millisecond allowance for harness overhead), crashing, or
  playing an illegal move loses the game. These are counted separately.
- Openings, seat-swapped pairs, logs and the Elo method are as in sections 9 and 10.

### Audit

Before a submission is rated, `tools/audit_open.py` scans its files for optimizers and
fitting loops, automated weight search, other engines' code or names, trained nets, books,
tablebases, large binary files, network access and engine calls at play time. Each
submission gets one line in the audit log: `PASS` or `FAIL: <reason>`. Only a `PASS` is rated.

Hand-written weights may be shipped as NumPy `.npz` or `.npy` files of plain numbers, up to
8 MB each. They are loaded without pickle and listed in the audit as a note. Any other
binary file above 64 KB fails the audit.

An engine that declares `max_threads` above 1 must offer the UCI option `Threads` and accept
the declared count. If it does not, the multi-CPU list is not rated and the reason is given.

### Cloud evaluation

`backend="modal"` plays each game in its own cloud container (`hwchess/modal_backend.py`).
Every batch is bound by four controls:

- The batch is reserved against one spend cap, shared by every caller through a ledger file
  (`hwchess/modal_budget.py`). A batch that does not fit raises `ModalCapExceeded`.
- The app is stopped explicitly when the batch ends, also when it ends with an error.
- A separate watchdog process stops the app if the controller dies or the batch overruns.
- After the stop, the batch waits until the app has zero containers, then records an upper
  bound of its cost: whole wall time, start-up and build included, on every container.

`python -m hwchess.modal_budget` prints the recorded total and the cap.

### Calls

```python
from hwchess.open_track import audit_submission, evaluate_open_submission

verdict = audit_submission(submission_dir)   # {"verdict": "PASS" or "FAIL", "reason", "flags"}
feedback = evaluate_open_submission(submission_dir, out_dir, previous_rating=None,
                                    min_games=100, threads=1)
```

`evaluate_open_submission` returns the same dictionary as `evaluate_submission`, plus
`audit`, `manifest` and `typical_depth`.

## 13. Change log

- v1, 2026-11-28: FIXED-track rating moves to the OPEN track's opponents: Stockfish on a
  10+0.1 clock instead of 10,000 nodes per move. Measured over 240 games, the node-limited
  Stockfish was 51 Elo weaker than the clocked one at the same label (95 percent interval 7
  to 97), and 152 Elo weaker at label 2100. Ratings made at 10,000 nodes are an older scale.
- v1, 2026-11-28: a FIXED-track net is never debited on a game clock. Its move choice and
  search are fixed harness code written for clarity, not speed (about 1 second per
  middlegame move at depth 2), so only its opponent plays on the clock.
- v1, 2026-11-28: head-to-head against the author model's own move choices added
  (`tools/head_to_head.py`, player spec `raw:<model>:<log folder>`). A player with
  `clock_exempt` set is not debited on the game clock. Queue manifests keep `build`.
- v1, 2026-11-28: cloud evaluation gets binding cost controls (section 12). The audit accepts
  numeric `.npz` and `.npy` weight files of any size up to 8 MB. An unsupported thread count
  is reported as a setup error before any game starts.
- v0, 2026-11-27: first provisional version, written before the design document.
- v0, 2026-11-27: Stockfish node limit lowered from 50,000 to 10,000 per move. Measured on
  the build machine, Stockfish took about 1 second per move at 50,000 nodes and 92 percent
  of each game's time. At 10,000 nodes it still reaches depth 7.
- v1, 2026-11-28: aligned with the written design. Net shape is now flexible: 1 to 3 hidden
  layers, at most 100,000 parameters, spec `hwchess-net-v1`. The [16, 8] shape and its files
  and hashes stay valid, so no earlier result is discarded. Search depth, Arm A, the Stockfish
  node limit and the Elo method were already as designed and are no longer provisional.
- v1, 2026-11-28: OPEN track added (section 12): submission contract, audit, clocked games.
- v1, 2026-11-28: opening split corrected to the final ruling. Authors only ever see
  `dev.epd`; `heldout.epd` is for occasional unseen checks; `final.epd` is now `eval.epd`
  openings 1000 to 1199. `rounds.epd` was removed before any game used it.
- v1, 2026-11-28: opening books split three ways: `dev.epd`, `rounds.epd` and the reserved
  `final.epd`. Adaptive match (`hwchess/adaptive.py`), rounds file and leaderboard added.
- v0, 2026-11-28: `tools/scoreboard.py` and `tools/ablate_hidden.py` added.
- v0, 2026-11-27: weak reference players, `MatchConfig.player`, the joint rating fit and the
  ladder and rating tools added. `Player.new_game` now takes a seed string.
