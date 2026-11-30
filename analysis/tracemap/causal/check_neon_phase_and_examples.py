#!/usr/bin/env python3
"""Supplement Neon L1A_phase_only ablation + extract exact worked-example numbers for tracemap.html."""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
TRACEMAP = HERE.parent
sys.path.insert(0, str(TRACEMAP / "neon"))
import make_weights as neon_mw

fens = [ln.strip() for ln in (HERE / "audit_433.fen").read_text().splitlines() if ln.strip()]
base_T = {k: np.array(v, copy=True) for k, v in np.load(TRACEMAP / "neon" / "weights.npz", allow_pickle=False).items()}
base_eval = np.array([neon_mw.eval_fen_ref(fen, base_T) for fen in fens], dtype=np.int64)

# 1. Neon L1A_phase_only (zero col 2 only)
T_ph = {k: np.array(v, copy=True) for k, v in base_T.items()}
T_ph["W_lin"][:, 2] = 0
ev_ph = np.array([neon_mw.eval_fen_ref(fen, T_ph) for fen in fens], dtype=np.int64)
d_ph = np.abs(ev_ph - base_eval).astype(np.float64)
row_ph = {
    "net": "neon-open-0029",
    "block": "L1A_phase_only_sub",
    "description": "  [sub] Layer 1A phase column only (W_lin[:,2] -> forces phase=0, 100% EG)",
    "mean_abs_delta_cp": round(float(np.mean(d_ph)), 3),
    "median_abs_delta_cp": round(float(np.median(d_ph)), 3),
    "max_abs_delta_cp": round(float(np.max(d_ph)), 3),
    "changed_positions": int(np.sum(d_ph > 0)),
    "total_positions": len(fens),
    "share_changed_pct": round(100.0 * float(np.mean(d_ph > 0)), 2),
}
print("L1A_phase_only_sub:", row_ph)

# 2. Verify why L1A_counts_only_sub drove every eval to 0
T_cnt = {k: np.array(v, copy=True) for k, v in base_T.items()}
T_cnt["W_lin"][:, 3:24] = 0
ev_cnt = np.array([neon_mw.eval_fen_ref(fen, T_cnt) for fen in fens], dtype=np.int64)
print("L1A_counts_only_sub max abs eval (should be 0 due to insufficient-material scale=0):", int(np.max(np.abs(ev_cnt))))

# 3. Also test L1A_counts_only WITH insufficient-material scale unit 46 disabled, to measure pure imbalance/synergy effect
T_cnt2 = {k: np.array(v, copy=True) for k, v in base_T.items()}
T_cnt2["W_lin"][:, 3:24] = 0
for u in range(46, 58):
    T_cnt2["W4_out"][:, u] = 0
ev_cnt2 = np.array([neon_mw.eval_fen_ref(fen, T_cnt2) for fen in fens], dtype=np.int64)
d_cnt2 = np.abs(ev_cnt2 - base_eval).astype(np.float64)
row_cnt2 = {
    "net": "neon-open-0029",
    "block": "L1A_counts_no_scale_sub",
    "description": "  [sub] Layer 1A counts zeroed with scale-gate GLU disabled (isolates non-scale effect)",
    "mean_abs_delta_cp": round(float(np.mean(d_cnt2)), 3),
    "median_abs_delta_cp": round(float(np.median(d_cnt2)), 3),
    "max_abs_delta_cp": round(float(np.max(d_cnt2)), 3),
    "changed_positions": int(np.sum(d_cnt2 > 0)),
    "total_positions": len(fens),
    "share_changed_pct": round(100.0 * float(np.mean(d_cnt2 > 0)), 2),
}
print("L1A_counts_no_scale_sub:", row_cnt2)

# Insert both sub-rows right after L1A_counts_only_sub in causal_results.json and causal_results.csv
cj = json.loads((HERE / "causal_results.json").read_text())
neon_list = [r for r in cj["neon"] if r["block"] not in ("L1A_phase_only_sub", "L1A_counts_no_scale_sub")]
idx = next(i for i, r in enumerate(neon_list) if r["block"] == "L1A_counts_only_sub")
neon_list.insert(idx + 1, row_cnt2)
neon_list.insert(idx, row_ph)
cj["neon"] = neon_list
(HERE / "causal_results.json").write_text(json.dumps(cj, indent=2) + "\n")

all_rows = cj["neon"] + cj["fable"] + cj["astra"]
fields = [
    "net", "block", "description", "mean_abs_delta_cp", "median_abs_delta_cp",
    "max_abs_delta_cp", "changed_positions", "total_positions", "share_changed_pct",
]
with open(HERE / "causal_results.csv", "w", newline="") as f:
    w = csv.DictWriter(f, lineterminator='\n', fieldnames=fields)
    w.writeheader()
    w.writerows(all_rows)

# ---------------------------------------------------------------------------
# Extract exact worked-example payloads for tracemap.html
# ---------------------------------------------------------------------------
examples = {}

# Worked Example 1: Neon's ray-clear neuron (e.g. e1=4 -> e8=60, between e2,e3,e4,e5,e6,e7 = 12,20,28,36,44,52)
_, _, pair_to_idx = neon_mw.build_w1_ray()
e1_e8_idx = pair_to_idx[(4, 60)]
col = base_T["W1_ray"][:, e1_e8_idx]
nz_rows = np.flatnonzero(col != 0)
btw_squares = sorted(set(int(r % 64) for r in nz_rows))
# Also check l2 edges referencing ray_id = e1_e8_idx + 1
ray_edges_mask = base_T["l2_ray"] == (e1_e8_idx + 1)
edge_indices = np.flatnonzero(ray_edges_mask).tolist()
examples["neon_ray_clear_e1_e8"] = {
    "ray_idx": int(e1_e8_idx),
    "s1": "e1 (sq 4)",
    "s2": "e8 (sq 60)",
    "between_squares": btw_squares,
    "between_names": [f"{'abcdefgh'[sq&7]}{(sq>>3)+1}" for sq in btw_squares],
    "b1_ray_val": int(base_T["b1_ray"][e1_e8_idx]),
    "w1_ray_nonzero_entries": int(len(nz_rows)),
    "w1_ray_zero_entries": int(768 - len(nz_rows)),
    "w1_ray_unique_nonzero_vals": [int(x) for x in np.unique(col[nz_rows])],
    "sample_nonzero_rows": [int(x) for x in nz_rows[:12]],
    "l2_edges_using_ray": len(edge_indices),
    "l2_edge_indices": edge_indices,
    "l2_planes_using_ray": [int(base_T["l2_plane"][i]) for i in edge_indices],
}

# Worked Example 2: Neon's banker's-rounding explicit zero + Quadratic King Safety GLU unit 0
examples["neon_explicit_zero_line874"] = {
    "formula": "round(-3 * 64 / 384) = round(-0.5) = 0",
    "python_val": round(-3 * 64 / 384),
    "count_affected_in_W1_k": 22,
    "line": 874,
}
# Neon GLU unit 0 (White king victim quadratic danger)
examples["neon_glu_unit0"] = {
    "W4a_nz": int(np.count_nonzero(base_T["W4a"][0])),
    "W4b_nz": int(np.count_nonzero(base_T["W4b"][0])),
    "W4a_equals_W4b": bool(np.array_equal(base_T["W4a"][0], base_T["W4b"][0])),
    "b4a_0": float(base_T["b4a"][0]),
    "b4b_0": float(base_T["b4b"][0]),
    "W4_out_0": [float(base_T["W4_out"][i, 0]) for i in range(3)],
}

# Worked Example 3: Fable's passed-pawn unit (White pawn on e6 = sq 44, rank r=5, file f=4)
fable_utr = json.loads((TRACEMAP / "fable" / "unit_trace_O3.json").read_text())["units"]
fable_w1 = np.fromfile(TRACEMAP / "fable" / "dump_O3" / "W1.bin", dtype="<i4").reshape(10128, 768)
fable_spec = np.fromfile(TRACEMAP / "fable" / "dump_O3" / "spec_entries.bin", dtype="<i4").reshape(-1, 4)
# Find White passed-pawn unit (create_line == 425, color == 0) whose own WP square is e6 (sq=44)
e6_unit = None
for u in fable_utr:
    if u["active"] and u["create_line"] == 425 and u["color"] == 0:
        m = u["post_unit"]
        if fable_w1[m, 0 * 64 + 44] == 8:
            e6_unit = u
            break
assert e6_unit is not None
m = e6_unit["post_unit"]
spec_u = fable_spec[fable_spec[:, 0] == m]
pieces_str = ["WP", "WN", "WB", "WR", "WQ", "WK", "BP", "BN", "BB", "BR", "BQ", "BK"]
def sq_name(sq): return f"{'abcdefgh'[sq&7]}{(sq>>3)+1}"
examples["fable_passed_pawn_e6"] = {
    "post_unit": int(m),
    "pre_unit": int(e6_unit["pre_unit"]),
    "create_line": 425,
    "nBias": int(e6_unit["nBias"]),
    "outMg": int(e6_unit["outMg"]),
    "outEg": int(e6_unit["outEg"]),
    "outK": [int(e6_unit["outK0"]), int(e6_unit["outK1"])],
    "spec_entries": [
        {"piece": pieces_str[int(pc)], "sq": sq_name(int(sq)), "sq_idx": int(sq), "w": int(w)}
        for _, pc, sq, w in spec_u
    ],
}

# Worked Example 4: Fable's King-Attack Layer 2 convex curve (lines 223-225 & 541-574)
# Find White "owner has a queen" unit (create_line 571, color 0) and a slider ring unit (create_line 541)
q_unit = next(u for u in fable_utr if u["active"] and u["create_line"] == 571 and u["color"] == 0)
examples["fable_king_l2"] = {
    "l2Bias": [64, 96, 128, 160],
    "l2Cap": [192, 160, 128, 96],
    "l2Out": [3, 15, 12, 15],
    "queen_unit_post": int(q_unit["post_unit"]),
    "queen_unit_outK1": int(q_unit["outK1"]),
    "curve_samples": [
        {"d": d, "penalty_cp": sum(min(max(d - b, 0), c) * w for b, c, w in zip([64,96,128,160],[192,160,128,96],[3,15,12,15])) // 8}
        for d in (0, 64, 96, 128, 160, 192, 224, 256)
    ],
}

# Worked Example 5: Astra's PSQT (White Knight & White Pawn) vs Smooth Trigonometric w1 (u=0, k=0)
astra_psqt = np.fromfile(TRACEMAP / "astra" / "dump_O3" / "psqt.bin", dtype="<f4")
astra_w1 = np.fromfile(TRACEMAP / "astra" / "dump_O3" / "w1.bin", dtype="<f4").reshape(16, 768)
astra_b1 = np.fromfile(TRACEMAP / "astra" / "dump_O3" / "b1.bin", dtype="<f4")
astra_w3 = np.fromfile(TRACEMAP / "astra" / "dump_O3" / "w3.bin", dtype="<f4")
# White Knight psqt [64:128], White Pawn psqt [0:64]
wn_psqt = astra_psqt[64:128].reshape(8, 8)  # rank 0 (rank 1) .. rank 7 (rank 8)
wp_psqt = astra_psqt[0:64].reshape(8, 8)
# Sample w1[0] values on White Pawn squares a2(8), d4(27), e4(28), e7(52) and Black Pawn e5(36)
examples["astra_psqt_and_w1"] = {
    "wn_psqt_rank8_to_1": [[int(x) for x in wn_psqt[r]] for r in range(7, -1, -1)],
    "wp_psqt_rank8_to_1": [[int(x) for x in wp_psqt[r]] for r in range(7, -1, -1)],
    "w1_u0_samples": {
        "WP_a2 (idx 8)": round(float(astra_w1[0, 8]), 6),
        "WP_d4 (idx 27)": round(float(astra_w1[0, 27]), 6),
        "WP_e4 (idx 28)": round(float(astra_w1[0, 28]), 6),
        "WP_e7 (idx 52)": round(float(astra_w1[0, 52]), 6),
        "BP_e5 (idx 420)": round(float(astra_w1[0, 384 + 36]), 6),
        "WN_f3 (idx 85)": round(float(astra_w1[0, 64 + 21]), 6),
    },
    "b1_all": [float(x) for x in astra_b1],
    "w3_all": [float(x) for x in astra_w3],
}

(HERE / "worked_examples.json").write_text(json.dumps(examples, indent=2) + "\n")
print("Saved worked_examples.json and updated causal_results!")
