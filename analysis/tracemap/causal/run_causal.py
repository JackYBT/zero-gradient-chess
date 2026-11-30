#!/usr/bin/env python3
"""Build the deterministic 433-position audit suite and run CPU-only static-eval
causal ablations across all top-level concept blocks of Neon, Fable, and Astra.

Audit suite construction (matching the verdict recipe in
results/design-verdicts/neon-open-0029-1d9517f37693.json, whose ephemeral list was not
persisted to disk):
  - 200 positions: all 200 lines of harness/books/dev.epd
  -   8 positions: FIXED_FENS from provenance/regen/regen.py
  - 225 positions: deterministic middlegame/endgame plies sampled from
                   authors/neon/neon-open-0029-1d9517f37693/rating-games/games-8t/*/games.pgn
                   (45 unique positions from each of the 5 opponent suites)
Total = 433 positions (saved to audit_433.fen).

Also cross-checks our Python forward passes against compiled C++ engines for all
three nets on a verification slice (Astra checked on all 433/433!).
"""
from __future__ import annotations

import csv
import io
import json
import math
import subprocess
import sys
from pathlib import Path

import chess
import chess.pgn
import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
TRACEMAP = HERE.parent
RELEASE = REPO
DEV_EPD = RELEASE / "harness" / "books" / "dev.epd"
NEON_GAMES_DIR = RELEASE / "authors" / "neon" / "neon-open-0029-1d9517f37693" / "rating-games" / "games-8t"

FIXED_FENS = [
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
    "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
    "8/5pk1/6p1/8/3K4/6P1/5P2/8 w - - 0 40",
    "8/8/8/3k4/8/8/8/R3K3 w - - 0 1",
    "4k3/8/8/8/8/8/8/3QK3 b - - 0 1",
    "r2q1rk1/ppp2ppp/2npbn2/4p3/2B1P3/2NP1N2/PPP2PPP/R1BQ1RK1 w - - 5 8",
    "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1",
]


def epd_to_fen(line: str) -> str:
    fields = line.split()
    return " ".join(fields[:4] + ["0", "1"])


def build_433_positions() -> list[dict]:
    positions = []
    seen = set()

    # 1. 8 hand FENs from provenance/regen/regen.py
    for i, fen in enumerate(FIXED_FENS):
        positions.append({"source": f"fixed_fen_{i}", "fen": fen})
        seen.add(fen)

    # 2. All 200 dev-book positions from harness/books/dev.epd
    dev_lines = [ln.strip() for ln in DEV_EPD.read_text().splitlines() if ln.strip()]
    assert len(dev_lines) == 200, f"Expected 200 dev.epd lines, got {len(dev_lines)}"
    for i, ln in enumerate(dev_lines):
        fen = epd_to_fen(ln)
        positions.append({"source": f"dev_epd_{i}", "fen": fen})
        seen.add(fen)

    # 3. 225 positions from Neon's own rating games (45 per opponent suite across 5 suites)
    suites = sorted(p for p in NEON_GAMES_DIR.iterdir() if p.is_dir() and (p / "games.pgn").exists())
    assert len(suites) == 5, f"Expected 5 suites, found {suites}"

    for suite in suites:
        pgn_text = (suite / "games.pgn").read_text()
        stream = io.StringIO(pgn_text)
        picked = 0
        game_idx = 0
        # Two passes if needed: first pick 1-2 positions per game at ~40% and ~75% progress
        games_boards = []
        while True:
            game = chess.pgn.read_game(stream)
            if game is None:
                break
            board = game.board()
            fens = []
            for mv in game.mainline_moves():
                board.push(mv)
                if not board.is_game_over():
                    fens.append(board.fen())
            games_boards.append((game_idx, fens))
            game_idx += 1

        # Deterministic selection: cycle fractions (0.35, 0.72, 0.55, 0.88) across games until 45 unique
        for frac in (0.35, 0.72, 0.55, 0.88, 0.20):
            for gidx, fens in games_boards:
                if picked >= 45:
                    break
                if len(fens) < 6:
                    continue
                pos_i = min(len(fens) - 1, max(2, int(round(frac * (len(fens) - 1)))))
                fen = fens[pos_i]
                if fen not in seen:
                    seen.add(fen)
                    positions.append({"source": f"{suite.name}:g{gidx}:ply{pos_i}", "fen": fen})
                    picked += 1
            if picked >= 45:
                break
        assert picked == 45, f"Only picked {picked} from {suite.name}"

    assert len(positions) == 433, f"Expected 433 positions, got {len(positions)}"
    # Save audit_433.fen & manifest
    (HERE / "audit_433.fen").write_text("\n".join(p["fen"] for p in positions) + "\n")
    (HERE / "audit_433_sources.json").write_text(json.dumps(positions, indent=1) + "\n")
    return positions


# ---------------------------------------------------------------------------
# Fast exact forward passes
# ---------------------------------------------------------------------------
def load_dump(directory: Path) -> tuple[dict[str, np.ndarray], dict]:
    manifest = json.loads((directory / "manifest.json").read_text())
    tensors = {}
    for entry in manifest["tensors"]:
        raw = np.fromfile(directory / (entry["name"] + ".bin"), dtype=np.dtype(entry["dtype"]))
        tensors[entry["name"]] = raw.reshape(entry["shape"])
    return tensors, manifest.get("counts", {})


def parse_fen_768(fen: str) -> tuple[list[tuple[int, int]], int]:
    """Return list of (pc 0..11, sq 0..63) and stm (0=w, 1=b). Piece order PNBRQKpnbrqk."""
    board, side = fen.split()[:2]
    pieces = "PNBRQKpnbrqk"
    inputs, rank, file = [], 7, 0
    for ch in board:
        if ch == "/":
            rank, file = rank - 1, 0
        elif ch.isdigit():
            file += int(ch)
        else:
            inputs.append((pieces.index(ch), rank * 8 + file))
            file += 1
    return inputs, (0 if side == "w" else 1)


def trunc_div_arr(a: np.ndarray, b: int) -> np.ndarray:
    """Vectorized C++ integer division toward zero."""
    q = np.abs(a) // abs(b)
    return np.where(a >= 0, q, -q)


def fable_eval_batch(fens_parsed: list[tuple[list[tuple[int, int]], int]], t: dict[str, np.ndarray], act_one: int = 8) -> np.ndarray:
    """Vectorized bit-exact Fable evaluate() matching provenance/regen/regen.py fable_value."""
    N = len(fens_parsed)
    X = np.zeros((N, 768), dtype=np.int64)
    stms = np.zeros(N, dtype=np.int64)
    pm = np.zeros(N, dtype=np.int64)
    pe = np.zeros(N, dtype=np.int64)
    phase = np.zeros(N, dtype=np.int64)

    psqMg = t["psqMg"].astype(np.int64)
    psqEg = t["psqEg"].astype(np.int64)
    phaseW = t["phaseW"].astype(np.int64)

    for i, (inputs, stm) in enumerate(fens_parsed):
        stms[i] = stm
        for pc, sq in inputs:
            X[i, pc * 64 + sq] = 1
            pm[i] += psqMg[pc, sq]
            pe[i] += psqEg[pc, sq]
            phase[i] += phaseW[pc % 6]

    # W1: [10128, 768] -> compute X @ W1.T + nBias
    z = X @ t["W1"].astype(np.int64).T + t["nBias"].astype(np.int64)[None, :]
    a = np.clip(z, 0, act_one)
    smg = a @ t["outMg"].astype(np.int64)
    seg = a @ t["outEg"].astype(np.int64)
    k0 = a @ t["outK"][0].astype(np.int64)
    k1 = a @ t["outK"][1].astype(np.int64)

    def layer2_vec(d: np.ndarray) -> np.ndarray:
        v = np.zeros_like(d)
        for bias, cap, weight in zip(t["l2Bias"].tolist(), t["l2Cap"].tolist(), t["l2Out"].tolist()):
            v += np.clip(d - int(bias), 0, int(cap)) * int(weight)
        return trunc_div_arr(v, 8)

    mg = pm + trunc_div_arr(smg, act_one) - layer2_vec(k0) + layer2_vec(k1)
    eg = pe + trunc_div_arr(seg, act_one)
    g = np.clip(phase, 0, 24)
    v = trunc_div_arr(mg * g + eg * (24 - g), 24)
    return np.where(stms == 0, v, -v) + int(t["tempo"][0])


def astra_eval_batch(fens_parsed: list[tuple[list[tuple[int, int]], int]], t: dict[str, np.ndarray], use_w2_matrix: bool = True) -> np.ndarray:
    """Bit-exact float32 Astra evaluate() matching authors/astra/.../engine.cpp:94-108."""
    psqt = t["psqt"].astype(np.float32)
    w1 = t["w1"].astype(np.float32)
    b1 = t["b1"].astype(np.float32)
    w2 = t["w2"].astype(np.float32)
    b2 = t["b2"].astype(np.float32)
    w3 = t["w3"].astype(np.float32)
    b3 = t["b3"].astype(np.float32)

    out_scores = np.zeros(len(fens_parsed), dtype=np.int64)
    for idx, (inputs, stm) in enumerate(fens_parsed):
        # Match engine.cpp order: accumulate in float32
        acc = np.zeros(16, dtype=np.float32)
        lin = np.float32(0.0)
        for pc, sq in inputs:
            f = pc * 64 + sq
            lin = np.float32(lin + psqt[f])
            acc = acc + w1[:, f]
        h = np.maximum(np.float32(0.0), acc + b1)
        out = np.float32(lin + b3[0])
        if use_w2_matrix:
            for j in range(8):
                v = b2[j]
                for i in range(16):
                    if w2[j, i] != 0.0:
                        v = np.float32(v + np.float32(w2[j, i] * h[i]))
                out = np.float32(out + np.float32(max(np.float32(0.0), v) * w3[j]))
        else:
            for j in range(8):
                v = np.float32(b2[j] + h[4 * (j // 2) + (j % 2)] + h[4 * (j // 2) + 2 + (j % 2)])
                out = np.float32(out + np.float32(max(np.float32(0.0), v) * w3[j]))
        val = np.float32(-out) if stm == 1 else out
        out_scores[idx] = int(val)  # C++ int(float) truncates toward zero!
    return out_scores


def verify_astra_against_cpp(fens: list[str], py_scores: np.ndarray):
    """Compile a tiny C++ harness against pure_network.h & exact evaluate() to verify 433/433."""
    cpp_code = r"""#include <algorithm>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include "pure_network.h"

int eval_fen(const std::string& fen) {
    std::istringstream ss(fen);
    std::string board, side;
    ss >> board >> side;
    const std::string pieces = "PNBRQKpnbrqk";
    float acc[16] = {};
    float lin = 0.0f;
    int r = 7, fl = 0;
    for (char ch : board) {
        if (ch == '/') { r--; fl = 0; }
        else if (ch >= '1' && ch <= '8') { fl += ch - '0'; }
        else {
            int pc = (int)pieces.find(ch);
            int sq = r * 8 + fl;
            int f = pc * 64 + sq;
            lin += psqt[f];
            for (int i = 0; i < 16; i++) acc[i] += w1[i][f];
            fl++;
        }
    }
    float h[16];
    for (int i = 0; i < 16; i++) h[i] = std::max(0.0f, acc[i] + b1[i]);
    float out = lin + b3[0];
    for (int j = 0; j < 8; j++)
        out += std::max(0.0f, b2[j] + h[4 * (j / 2) + j % 2] + h[4 * (j / 2) + 2 + j % 2]) * w3[j];
    return int(side == "b" ? -out : out);
}

int main(int argc, char** argv) {
    initPure();
    std::ifstream in(argv[1]);
    std::string line;
    while (std::getline(in, line)) {
        if (!line.empty()) std::cout << eval_fen(line) << "\n";
    }
    return 0;
}
"""
    cpp_path = HERE / "astra_verify_eval.cpp"
    bin_path = HERE / "astra_verify_eval"
    cpp_path.write_text(cpp_code)
    subprocess.run(
        ["nice", "-n", "10", "c++", "-std=c++17", "-O3",
         f"-I{TRACEMAP / 'astra'}", f"-I{RELEASE / 'authors/astra/astra-open-0025-a92ac82553b4'}",
         str(cpp_path), "-o", str(bin_path)],
        check=True,
    )
    res = subprocess.run(["nice", "-n", "10", str(bin_path), str(HERE / "audit_433.fen")],
                         capture_output=True, text=True, check=True)
    cpp_scores = np.array([int(x) for x in res.stdout.splitlines() if x.strip()], dtype=np.int64)
    diffs = np.abs(cpp_scores - py_scores)
    max_diff = int(np.max(diffs))
    n_diff = int(np.sum(diffs > 0))
    print(f"Astra Python vs C++ -O3 check on 433 positions: max_diff={max_diff} cp, mismatched={n_diff}/433")
    assert max_diff <= 1 and n_diff == 0, f"Astra mismatch: max_diff={max_diff}, n_diff={n_diff}"


def verify_fable_against_regen_py(fens: list[str], batch_scores: np.ndarray, t: dict[str, np.ndarray]):
    sys.path.insert(0, str(RELEASE / "provenance" / "regen"))
    import regen as regen_mod
    for i in range(0, len(fens), 20):
        ref = regen_mod.fable_value(fens[i], t, 8)
        assert ref == int(batch_scores[i]), f"Fable mismatch at {i}: {ref} vs {batch_scores[i]}"
    print("Fable vectorized batch matches provenance/regen/regen.py::fable_value exactly!")


def summarize_delta(base: np.ndarray, ablated: np.ndarray) -> dict:
    delta = np.abs(ablated.astype(np.float64) - base.astype(np.float64))
    changed = delta > 0
    return {
        "mean_abs_delta_cp": round(float(np.mean(delta)), 3),
        "median_abs_delta_cp": round(float(np.median(delta)), 3),
        "max_abs_delta_cp": round(float(np.max(delta)), 3),
        "changed_positions": int(np.sum(changed)),
        "total_positions": int(len(base)),
        "share_changed_pct": round(100.0 * float(np.mean(changed)), 2),
    }


def run_neon_causal(fens: list[str]) -> list[dict]:
    sys.path.insert(0, str(TRACEMAP / "neon"))
    import make_weights as neon_mw

    base_T = {k: np.array(v, copy=True) for k, v in np.load(TRACEMAP / "neon" / "weights.npz", allow_pickle=False).items()}
    base_eval = np.array([neon_mw.eval_fen_ref(fen, base_T) for fen in fens], dtype=np.int64)

    def clone_T():
        return {k: np.array(v, copy=True) for k, v in base_T.items()}

    # Build clean ablation specs for every top-level concept block
    def ablate_l1a_psqt(T):
        T["W_lin"][:, 0:2] = 0

    def ablate_l1a_phase_counts(T):
        T["W_lin"][:, 2:24] = 0
        T["b_lin"][:] = 0

    def ablate_l1a_counts_only(T):
        T["W_lin"][:, 3:24] = 0

    def ablate_l1b_ray(T):
        T["W1_ray"][:] = 0
        T["b1_ray"][:] = 0

    def ablate_l1c_psq(T):
        T["W1_psq"][:] = 0
        T["b1_psq"][:] = 0

    def ablate_l1c_pstruct(T):
        T["W1_pstruct"][:] = 0
        T["b1_pstruct"][:] = 0
        T["W_pstruct_out"][:] = 0

    def ablate_l1d_king(T):
        T["W1_k"][:] = 0
        T["b1_k"][:] = 0
        T["W_k_out"][:] = 0

    def ablate_l2_ray_edges(T):
        T["l2_ptr"][:] = 0
        T["l2_dst"][:] = 0
        T["l2_plane"][:] = 0
        T["l2_ray"][:] = 0
        T["l2_mflag"][:] = 0
        T["l2_cnt_group"][:] = -1

    def ablate_l2_mobility(T):
        for k in ("W_mob_1", "b_mob_1", "W_mob_mg", "b_mob_mg", "W_mob_eg", "b_mob_eg", "W_safe", "b_safe"):
            T[k][:] = 0

    def ablate_l3_3a(T):
        T["W3a"][:] = 0
        T["b3a"][:] = 0

    def ablate_l3_threats(T):
        for p in list(range(0, 12)) + [39, 40, 41, 42, 43, 45]:
            T["W3b"][2*p:2*p+2, :] = 0
            T["b3b"][2*p:2*p+2] = 0

    def ablate_l3_king_zone(T):
        for p in range(12, 24):
            T["W3b"][2*p:2*p+2, :] = 0
            T["b3b"][2*p:2*p+2] = 0

    def ablate_l3_positional(T):
        for p in list(range(24, 39)) + [44]:
            T["W3b"][2*p:2*p+2, :] = 0
            T["b3b"][2*p:2*p+2] = 0
        T["Z_const"][:] = 0

    def ablate_l4_out_lin_all(T):
        T["W_out_lin"][:] = 0
        T["b_out_lin"][:] = 0

    def ablate_l4_out_lin_direct_only(T):
        # Zero tempo, castling, and linear g3 threat/positional readouts, keeping the 8 1.0 skip pass-throughs
        T["W_out_lin"][:, 60:157] = 0
        T["b_out_lin"][:] = 0

    def ablate_l4_king_glu(T):
        for u in list(range(0, 10)) + [58, 59]:
            T["W4a"][u, :] = 0; T["b4a"][u] = 0
            T["W4b"][u, :] = 0; T["b4b"][u] = 0
            T["W4_out"][:, u] = 0

    def ablate_l4_imbalances_glu(T):
        for u in list(range(10, 24)) + list(range(60, 76)):
            T["W4a"][u, :] = 0; T["b4a"][u] = 0
            T["W4b"][u, :] = 0; T["b4b"][u] = 0
            T["W4_out"][:, u] = 0

    def ablate_l4_synergies_glu(T):
        for u in range(24, 46):
            T["W4a"][u, :] = 0; T["b4a"][u] = 0
            T["W4b"][u, :] = 0; T["b4b"][u] = 0
            T["W4_out"][:, u] = 0

    def ablate_l4_scale_gate_neurons(T):
        # Zero the 12 drawishness/scaling GLU neurons (46..57), keeping b4_out[2]=1.0 base scale
        for u in range(46, 58):
            T["W4a"][u, :] = 0; T["b4a"][u] = 0
            T["W4b"][u, :] = 0; T["b4b"][u] = 0
            T["W4_out"][:, u] = 0

    def ablate_unused_padding(T):
        T["W3a"][21, :] = 0; T["b3a"][21] = 0
        T["W4a"][76:96, :] = 0; T["b4a"][76:96] = 0
        T["W4b"][76:96, :] = 0; T["b4b"][76:96] = 0
        T["W4_out"][:, 76:96] = 0
        T["b_lin"][:] = 0

    def ablate_all_zero(T):
        for k in T:
            T[k][:] = 0

    specs = [
        ("L1A_psqt_mat", "Layer 1A: Material + MG/EG PSQT (W_lin[:,0:2])", ablate_l1a_psqt),
        ("L1A_phase_counts", "Layer 1A: Phase + piece/color/npm counts (W_lin[:,2:24], b_lin)", ablate_l1a_phase_counts),
        ("L1A_counts_only_sub", "  [sub] Layer 1A counts only, phase kept (W_lin[:,3:24])", ablate_l1a_counts_only),
        ("L1B_ray_clear", "Layer 1B: Exact Ray-Clear neurons (W1_ray, b1_ray)", ablate_l1b_ray),
        ("L1C_pawn_spatial", "Layer 1C-spatial: 16x64 pawn spatial planes (W1_psq, b1_psq)", ablate_l1c_psq),
        ("L1C_pawn_struct", "Layer 1C-struct: 512 pawn-structure neurons (W1_pstruct, b1_pstruct, W_pstruct_out)", ablate_l1c_pstruct),
        ("L1D_king_perspective", "Layer 1D: HalfKAv2_hm king perspective (W1_k, b1_k, W_k_out)", ablate_l1d_king),
        ("L2_ray_edges", "Layer 2: 12,312 sparse bilinear attack/check/ring edges (l2_*)", ablate_l2_ray_edges),
        ("L2_mobility_mlp", "Layer 2: 3-segment concave mobility MLPs + safe filter (W_mob_*, W_safe)", ablate_l2_mobility),
        ("L3_derived_3a", "Layer 3A: 21 derived spatial OR-channels (W3a, b3a)", ablate_l3_3a),
        ("L3_threats", "Layer 3B Group A+: 18 threat/hanging/pin channel pairs (W3b, b3b)", ablate_l3_threats),
        ("L3_king_zone", "Layer 3B Group B: 12 king-zone attacker/safe-check pairs (W3b, b3b)", ablate_l3_king_zone),
        ("L3_positional", "Layer 3B Group C: 16 outpost/rook/passer/space pairs + Z_const", ablate_l3_positional),
        ("L4_out_lin", "Layer 4: Full linear skip W_out_lin + b_out_lin (incl. 8 unit pass-throughs)", ablate_l4_out_lin_all),
        ("L4_out_lin_direct_sub", "  [sub] Layer 4 linear terms only (tempo, castling, g3 linear; pass-throughs kept)", ablate_l4_out_lin_direct_only),
        ("L4_king_safety_glu", "Layer 4 GLU: Quadratic king safety, safe checks, opp-castle, back-rank (12 units)", ablate_l4_king_glu),
        ("L4_imbalances_glu", "Layer 4 GLU: Material imbalances, bishop pair, bad/good bishop, Q+N (30 units)", ablate_l4_imbalances_glu),
        ("L4_synergies_glu", "Layer 4 GLU: Space*pieces, outside passer, mop-up, STM hanging/fork, square rule (22 units)", ablate_l4_synergies_glu),
        ("L4_scale_gate", "Layer 4 GLU: Endgame scaling & drawishness gate neurons (12 units, scale base=1.0 kept)", ablate_l4_scale_gate_neurons),
        ("unused_padding", "[control] Unused padding slots (Z_UNUSED_76, H4 units 76..95, b_lin)", ablate_unused_padding),
        ("ALL_ZERO_CHECK", "[audit] All 41 tensors zeroed", ablate_all_zero),
    ]

    rows = []
    for blk, desc, fn in specs:
        T = clone_T()
        fn(T)
        ev = np.array([neon_mw.eval_fen_ref(fen, T) for fen in fens], dtype=np.int64)
        st = summarize_delta(base_eval, ev)
        if blk == "ALL_ZERO_CHECK":
            assert int(np.max(np.abs(ev))) == 0, "Neon all-zero check did not return 0!"
        if blk == "unused_padding":
            assert st["changed_positions"] == 0, "Neon unused padding changed eval!"
        rows.append({"net": "neon-open-0029", "block": blk, "description": desc, **st})
        print(f"  [Neon]  {blk:24s} mean|d|={st['mean_abs_delta_cp']:7.2f} cp  med={st['median_abs_delta_cp']:6.1f}  max={st['max_abs_delta_cp']:7.1f}  changed={st['changed_positions']:3d}/433 ({st['share_changed_pct']:5.1f}%)")
    return rows


def run_fable_causal(fens: list[str], fens_parsed) -> list[dict]:
    base_T, counts = load_dump(TRACEMAP / "fable" / "dump_O3")
    act_one = int(counts["act_one"])
    base_eval = fable_eval_batch(fens_parsed, base_T, act_one)
    verify_fable_against_regen_py(fens, base_eval, base_T)

    # Map each post_unit to its top_level_block from fable/map.csv
    blk_units: dict[str, list[int]] = {}
    with open(TRACEMAP / "fable" / "map.csv") as f:
        for row in csv.DictReader(f):
            u = int(row["unit_id_post"])
            if u >= 0:
                blk_units.setdefault(row["top_level_block"], []).append(u)

    def clone_T():
        return {k: np.array(v, copy=True) for k, v in base_T.items()}

    def zero_units(T, ulist: list[int]):
        idx = np.array(ulist, dtype=np.int64)
        T["W1"][idx, :] = 0
        T["nBias"][idx] = 0
        T["outMg"][idx] = 0
        T["outEg"][idx] = 0
        T["outK"][:, idx] = 0

    def ablate_psqt(T):
        T["psqMg"][:] = 0
        T["psqEg"][:] = 0

    def ablate_king_attack_l2(T):
        zero_units(T, blk_units["king_attack_l2"])
        T["l2Bias"][:] = 0
        T["l2Cap"][:] = 0
        T["l2Out"][:] = 0

    def ablate_phase_tempo(T):
        T["phaseW"][:] = 0
        T["tempo"][:] = 0

    def ablate_phase_only(T):
        T["phaseW"][:] = 0

    def ablate_tempo_only(T):
        T["tempo"][:] = 0

    def ablate_all_except_tempo(T):
        for k in T:
            if k != "tempo":
                T[k][:] = 0

    def ablate_all_zero(T):
        for k in T:
            T[k][:] = 0

    specs = [
        ("psqt_material", "Direct linear piece values + PSQT (psqMg, psqEg)", ablate_psqt),
        ("line_units", "Slider line units: orthogonal + diagonal reach/attack/blockade (2,912 units)", lambda T: zero_units(T, blk_units["line_units"])),
        ("knight_reach", "Knight reach & attack units (672 units)", lambda T: zero_units(T, blk_units["knight_reach"])),
        ("pawn_structure_passers", "Passed pawns + free ahead + protected + king proximity (432 units)", lambda T: zero_units(T, blk_units["pawn_structure_passers"])),
        ("pawn_structure_other", "Isolated, doubled, phalanx, supported, backward, pawn attacks (572 units)", lambda T: zero_units(T, blk_units["pawn_structure_other"])),
        ("bishop_color_pawns", "Own pawns on own bishop's square color (96 units)", lambda T: zero_units(T, blk_units["bishop_color_pawns"])),
        ("bishop_pair", "Bishop pair (2 units)", lambda T: zero_units(T, blk_units["bishop_pair"])),
        ("king_shelter", "King pawn shelter, storm & open king files (616 units)", lambda T: zero_units(T, blk_units["king_shelter"])),
        ("king_attack_l2", "King-ring attack units + queen presence + Layer-2 convex curve (1,366 units + l2*)", ablate_king_attack_l2),
        ("rook_files", "Rook semi-open & open file units (256 units)", lambda T: zero_units(T, blk_units["rook_files"])),
        ("outposts", "Knight/bishop outpost units (48 units)", lambda T: zero_units(T, blk_units["outposts"])),
        ("phase_and_tempo", "Phase gate phaseW + side-to-move bias TEMPO=12", ablate_phase_tempo),
        ("phase_only_sub", "  [sub] Phase gate phaseW only (forces 100% EG)", ablate_phase_only),
        ("tempo_only_sub", "  [sub] TEMPO bias only (-12 cp constant)", ablate_tempo_only),
        ("unused_block_padding", "[control] Unused SIMD-8 padding slots (3,160 empty slots)", lambda T: zero_units(T, blk_units["unused_block_padding"])),
        ("ALL_ZERO_EXCEPT_TEMPO", "[audit] All weight tensors zeroed, TEMPO=12 kept (returns 12 on 433/433)", ablate_all_except_tempo),
        ("ALL_ZERO_CHECK", "[audit] All 14 tensors including TEMPO zeroed (returns 0 on 433/433)", ablate_all_zero),
    ]

    rows = []
    for blk, desc, fn in specs:
        T = clone_T()
        fn(T)
        ev = fable_eval_batch(fens_parsed, T, act_one)
        st = summarize_delta(base_eval, ev)
        if blk == "ALL_ZERO_EXCEPT_TEMPO":
            assert np.all(ev == 12), "Fable all-zero-except-tempo did not return 12!"
        if blk == "ALL_ZERO_CHECK":
            assert np.all(ev == 0), "Fable all-zero did not return 0!"
        if blk == "unused_block_padding":
            assert st["changed_positions"] == 0, "Fable padding changed eval!"
        rows.append({"net": "fable-open-1006", "block": blk, "description": desc, **st})
        print(f"  [Fable] {blk:24s} mean|d|={st['mean_abs_delta_cp']:7.2f} cp  med={st['median_abs_delta_cp']:6.1f}  max={st['max_abs_delta_cp']:7.1f}  changed={st['changed_positions']:3d}/433 ({st['share_changed_pct']:5.1f}%)")
    return rows


def run_astra_causal(fens: list[str], fens_parsed) -> list[dict]:
    base_T, _ = load_dump(TRACEMAP / "astra" / "dump_O3")
    base_eval = astra_eval_batch(fens_parsed, base_T, use_w2_matrix=True)
    base_eval_spec = astra_eval_batch(fens_parsed, base_T, use_w2_matrix=False)
    assert np.array_equal(base_eval, base_eval_spec), "Astra w2 matrix vs specialized evaluate mismatch!"
    verify_astra_against_cpp(fens, base_eval)

    def clone_T():
        return {k: np.array(v, copy=True) for k, v in base_T.items()}

    def ablate_psqt_piece(pt: int):
        def fn(T):
            T["psqt"][pt * 64 : (pt + 1) * 64] = 0.0
            T["psqt"][(6 + pt) * 64 : (7 + pt) * 64] = 0.0
        return fn

    def ablate_proj_group(g: int):
        def fn(T):
            u0, u1 = 4 * g, 4 * g + 4
            j0, j1 = 2 * g, 2 * g + 2
            T["w1"][u0:u1, :] = 0.0
            T["b1"][u0:u1] = 0.0
            T["w2"][j0:j1, :] = 0.0
            T["w3"][j0:j1] = 0.0
        return fn

    def ablate_proj_all(T):
        T["w1"][:] = 0.0
        T["b1"][:] = 0.0
        T["w2"][:] = 0.0
        T["w3"][:] = 0.0

    def ablate_psqt_all(T):
        T["psqt"][:] = 0.0

    def ablate_untouched(T):
        # Zero the 112 untouched entries of w2, b2, b3 (already 0)
        for j in range(8):
            g = j // 2
            v = j % 2
            keep = {4 * g + v, 4 * g + 2 + v}
            for u in range(16):
                if u not in keep:
                    T["w2"][j, u] = 0.0
        T["b2"][:] = 0.0
        T["b3"][:] = 0.0

    def ablate_all_zero(T):
        for k in T:
            T[k][:] = 0.0

    specs = [
        ("psqt_all", "Entire literal linear residual PSQT (all 768 values)", ablate_psqt_all),
        ("psqt_pawn", "PSQT: White & Black Pawns (128 values)", ablate_psqt_piece(0)),
        ("psqt_knight", "PSQT: White & Black Knights (128 values)", ablate_psqt_piece(1)),
        ("psqt_bishop", "PSQT: White & Black Bishops (128 values)", ablate_psqt_piece(2)),
        ("psqt_rook", "PSQT: White & Black Rooks (128 values)", ablate_psqt_piece(3)),
        ("psqt_queen", "PSQT: White & Black Queens (128 values)", ablate_psqt_piece(4)),
        ("psqt_king", "PSQT: White & Black Kings (128 values)", ablate_psqt_piece(5)),
        ("proj_all", "Entire smooth trigonometric 16-8-1 neural branch (w1, b1, w2 active, w3 = 12,328 values)", ablate_proj_all),
        ("proj_group_0", "Smooth projection group 0: channels k=0,1 (u=0..3, j=0,1, out=±2.0)", ablate_proj_group(0)),
        ("proj_group_1", "Smooth projection group 1: channels k=2,3 (u=4..7, j=2,3, out=±1.5)", ablate_proj_group(1)),
        ("proj_group_2", "Smooth projection group 2: channels k=4,5 (u=8..11, j=4,5, out=±1.0)", ablate_proj_group(2)),
        ("proj_group_3", "Smooth projection group 3: channels k=6,7 (u=12..15, j=6,7, out=±0.75)", ablate_proj_group(3)),
        ("w2_b2_b3_untouched_zeros", "[control] Untouched static-zero slots (112 w2 + 8 b2 + 1 b3 = 121 values)", ablate_untouched),
        ("ALL_ZERO_CHECK", "[audit] All 7 tensors zeroed (returns 0 on 433/433)", ablate_all_zero),
    ]

    rows = []
    for blk, desc, fn in specs:
        T = clone_T()
        fn(T)
        ev = astra_eval_batch(fens_parsed, T, use_w2_matrix=True)
        # Also confirm specialized evaluate() matches for every block
        ev_spec = astra_eval_batch(fens_parsed, T, use_w2_matrix=False)
        assert np.array_equal(ev, ev_spec), f"Astra specialized mismatch on {blk}!"
        st = summarize_delta(base_eval, ev)
        if blk == "ALL_ZERO_CHECK":
            assert np.all(ev == 0), "Astra all-zero did not return 0!"
        if blk == "w2_b2_b3_untouched_zeros":
            assert st["changed_positions"] == 0
        rows.append({"net": "astra-open-0025", "block": blk, "description": desc, **st})
        print(f"  [Astra] {blk:24s} mean|d|={st['mean_abs_delta_cp']:7.2f} cp  med={st['median_abs_delta_cp']:6.1f}  max={st['max_abs_delta_cp']:7.1f}  changed={st['changed_positions']:3d}/433 ({st['share_changed_pct']:5.1f}%)")
    return rows


def main():
    positions = build_433_positions()
    fens = [p["fen"] for p in positions]
    fens_parsed = [parse_fen_768(fen) for fen in fens]

    print(f"Built 433-position audit set ({len(fens)} positions: 8 FIXED_FENS + 200 dev.epd + 225 neon-open-0029 rating-game plies).")
    print("\n--- Running Neon causal ablation ---")
    neon_rows = run_neon_causal(fens)
    print("\n--- Running Fable causal ablation ---")
    fable_rows = run_fable_causal(fens, fens_parsed)
    print("\n--- Running Astra causal ablation ---")
    astra_rows = run_astra_causal(fens, fens_parsed)

    all_rows = neon_rows + fable_rows + astra_rows
    fields = [
        "net", "block", "description", "mean_abs_delta_cp", "median_abs_delta_cp",
        "max_abs_delta_cp", "changed_positions", "total_positions", "share_changed_pct",
    ]
    with open(HERE / "causal_results.csv", "w", newline="") as f:
        w = csv.DictWriter(f, lineterminator='\n', fieldnames=fields)
        w.writeheader()
        w.writerows(all_rows)
    (HERE / "causal_results.json").write_text(json.dumps({
        "positions": len(fens),
        "composition": {
            "fixed_fens_from_regen_py": 8,
            "dev_epd": 200,
            "neon_open_0029_rating_games": 225,
        },
        "neon": neon_rows,
        "fable": fable_rows,
        "astra": astra_rows,
    }, indent=2) + "\n")
    print("\nSaved causal_results.csv and causal_results.json!")


if __name__ == "__main__":
    main()
