# Astra OPEN 25: audit map

Build with neither CLASSICAL_BRANCH nor HYBRID_BRANCH. Only pure_network.h supplies evaluation weights. Other authored evaluation files are historical alternatives, not this entry's evaluator.

## Evaluation

The input is 768 binary piece/color/square occupancies. `feature` indexes those raw inputs. `inputDelta` and `updateMoveNet` maintain the first affine layer and linear residual. The forward pass is a raw-input linear residual plus a 768→16→8→1 ReLU network, with Black-to-move output sign reversal. First-layer coefficients are deterministically generated from the explicit authored constants and smooth spatial formulas in `initPure`. The sparse second layer has an algebraically equivalent specialized implementation.

No mobility, attacks, king safety, pawn structure, material phase, search history or other derived chess features enter this forward pass. No network coefficients change at runtime.

Expanded parameter count: residual 768; first layer 768×16+16; second layer 16×8+8; output 8+1. Total **13,217**, including zeros and biases. Unchanged this round.

## Search and rules

`search_body.inc`: PVS, null move with deep verification, capture ProbCut, quiet LMR, check/singular extensions and TT bounds.

`engine.cpp`: legal board updates, bitboard move generation, incremental raw-input network updates, quiescence including initial quiet checks, rule-terminal checks, iterative deepening and clock deadlines.

`move_picker.h`: hash-first single-list staged ordering restored from my revision 14; safe scratch initialization and hash removal before scoring.

`parallel_tt.h`: four-way atomic shared TT, private contexts, UCI Threads 1–8. Completed iterations vote; TT-led root ordering restored. `history.h` and `exchange.h` are search-only. In particular, shallow main-search SEE pruning skips computation for quiet moves whose destination has no enemy attacker. None of that computation enters evaluation.

Search histories are not evaluation weights. No external engines, subprocesses, network access, opening books or tablebases are used in play.

Build: `c++ -std=c++17 -O3 -DNDEBUG -pthread engine.cpp -o engine`

Run: `./run.sh`
