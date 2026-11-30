#!/usr/bin/env python3
"""Dynamic program-to-weights tracer for Neon (neon-open-0029, make_weights.py).

Instruments a verbatim copy of make_weights.py at AST/runtime level without shifting
any source line numbers. Every tensor allocation and element write records:
  - tensor name, exact shape/index, final value
  - write classification (nonzero, explicit_zero_write, untouched_default_sparse, untouched_default_padding)
  - immediate file:line, caller file:line, function name
  - concept label taken strictly from make_weights.py's own comments & identifiers.

Verifies bit-identical sha256 per tensor (41/41) and container .npz sha256 against
provenance/reproduce.sh reference output and provenance/REGENERATE.json.
"""
from __future__ import annotations

import ast
import csv
import hashlib
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
MAKE_WEIGHTS = HERE / "make_weights.py"
REF_NPZ = HERE.parent / "ref_build" / "out" / "neon-weights.npz"
SHIPPED_NPZ = REPO / "authors/neon/neon-open-0029-1d9517f37693/weights.npz"
REGEN_JSON = REPO / "provenance/REGENERATE.json"
SRC_REL = "authors/neon/neon-open-0029-1d9517f37693/make_weights.py"

HELPER_FUNCS = {
    "alloc_ps",
    "add_edge",
    "set_or",
    "set_and_pair",
    "add_g3_lin",
    "alloc_glu",
    "set_king_danger_vec",
    "make_pwl",
}

FUNC_NAMES: list[str] = [""]
FUNC_TO_ID: dict[str, int] = {"": 0}


def get_func_id(name: str) -> int:
    fid = FUNC_TO_ID.get(name)
    if fid is None:
        fid = len(FUNC_NAMES)
        FUNC_NAMES.append(name)
        FUNC_TO_ID[name] = fid
    return fid


def capture_site(skip: int = 2) -> tuple[int, int, str]:
    """Return (immediate_line, caller_line, outer_func_name) inside make_weights.py."""
    f = sys._getframe(skip)
    while f is not None and f.f_code.co_filename != str(MAKE_WEIGHTS):
        f = f.f_back
    if f is None:
        return 0, 0, ""
    imm_line = f.f_lineno
    imm_func = f.f_code.co_name
    caller_line = imm_line
    outer_func = imm_func
    # Walk out of nested helper closures inside build_* functions
    cur = f
    while cur.f_code.co_name in HELPER_FUNCS and cur.f_back is not None and cur.f_back.f_code.co_filename == str(MAKE_WEIGHTS):
        cur = cur.f_back
        caller_line = cur.f_lineno
        outer_func = cur.f_code.co_name
    func_label = outer_func if outer_func == imm_func else f"{outer_func}->{imm_func}"
    return imm_line, caller_line, func_label


class TracedList(list):
    """List wrapper that records (imm_line, caller_line, func) for every element."""
    def __init__(self, name: str, init_items, alloc_line: int):
        super().__init__(init_items)
        self.trace_name = name
        self.alloc_line = alloc_line
        self.imm_lines: list[int] = [alloc_line] * len(init_items)
        self.caller_lines: list[int] = [alloc_line] * len(init_items)
        self.funcs: list[str] = ["build_layer2"] * len(init_items)
        self.explicit: list[bool] = [True] * len(init_items)

    def append(self, item):
        imm, caller, fn = capture_site(2)
        super().append(item)
        self.imm_lines.append(imm)
        self.caller_lines.append(caller)
        self.funcs.append(fn)
        self.explicit.append(True)


class TracedArray(np.ndarray):
    """ndarray subclass tracking per-cell write sites and counts without changing values."""

    def __new__(cls, input_array, alloc_line: int = 0, alloc_func: str = "", init_explicit: bool = False):
        obj = np.asarray(input_array).view(cls)
        shape = obj.shape
        obj._alloc_line = alloc_line
        obj._alloc_func = alloc_func
        obj._init_explicit = init_explicit
        init_line = alloc_line if init_explicit else 0
        init_fid = get_func_id(alloc_func) if init_explicit else 0
        obj._imm_line = np.full(shape, init_line, dtype=np.int32)
        obj._caller_line = np.full(shape, init_line, dtype=np.int32)
        obj._func_id = np.full(shape, init_fid, dtype=np.int16)
        obj._write_count = np.full(shape, 1 if init_explicit else 0, dtype=np.int32)
        obj._multi_sites = {}  # flat_idx -> set of (imm_line, caller_line)
        obj._frozen = False
        return obj

    def __array_finalize__(self, obj):
        # Derived arrays / views (.astype, .copy, +, @, clip) must NOT alias the
        # weight tensor's trace buffers; only the original TracedArray records writes.
        self._alloc_line = 0
        self._alloc_func = ""
        self._init_explicit = False
        self._imm_line = None
        self._caller_line = None
        self._func_id = None
        self._write_count = None
        self._multi_sites = None
        self._frozen = True

    def __setitem__(self, key, value):
        if self._imm_line is not None and not self._frozen:
            imm, caller, fn = capture_site(2)
            if imm != 0:
                fid = get_func_id(fn)
                prev_cnt = self._write_count[key]
                # Track multi-site updates on scalar indices
                if np.isscalar(prev_cnt):
                    if int(prev_cnt) >= 1:
                        prev_imm = int(self._imm_line[key])
                        prev_cal = int(self._caller_line[key])
                        if (prev_imm, prev_cal) != (imm, caller):
                            idx_tuple = key if isinstance(key, tuple) else (key,)
                            flat_i = int(np.ravel_multi_index(idx_tuple, self.shape))
                            s = self._multi_sites.setdefault(flat_i, {(prev_imm, prev_cal)})
                            s.add((imm, caller))
                self._imm_line[key] = imm
                self._caller_line[key] = caller
                self._func_id[key] = fid
                self._write_count[key] = prev_cnt + 1
        super().__setitem__(key, value)


class NumpyProxy:
    """Proxy around numpy that returns TracedArray for tensor creation inside build_*."""

    def __init__(self):
        self._np = np
        self.saved_tensors: dict[str, TracedArray] = {}
        self.saved_path: str = ""

    def __getattr__(self, name):
        return getattr(self._np, name)

    def _in_builder(self) -> tuple[bool, int, str]:
        f = sys._getframe(2)
        while f is not None and f.f_code.co_filename != str(MAKE_WEIGHTS):
            f = f.f_back
        if f is None:
            return False, 0, ""
        fn = f.f_code.co_name
        return fn.startswith("build_"), f.f_lineno, fn

    def zeros(self, shape, dtype=float, *args, **kwargs):
        arr = self._np.zeros(shape, dtype=dtype, *args, **kwargs)
        in_b, line, fn = self._in_builder()
        if in_b:
            return TracedArray(arr, alloc_line=line, alloc_func=fn, init_explicit=False)
        return arr

    def ones(self, shape, dtype=None, *args, **kwargs):
        arr = self._np.ones(shape, dtype=dtype, *args, **kwargs)
        in_b, line, fn = self._in_builder()
        if in_b:
            return TracedArray(arr, alloc_line=line, alloc_func=fn, init_explicit=True)
        return arr

    def full(self, shape, fill_value, dtype=None, *args, **kwargs):
        arr = self._np.full(shape, fill_value, dtype=dtype, *args, **kwargs)
        in_b, line, fn = self._in_builder()
        if in_b:
            return TracedArray(arr, alloc_line=line, alloc_func=fn, init_explicit=True)
        return arr

    def array(self, obj, dtype=None, *args, **kwargs):
        arr = self._np.array(obj, dtype=dtype, *args, **kwargs)
        in_b, line, fn = self._in_builder()
        if in_b:
            if isinstance(obj, TracedList):
                ta = TracedArray(arr, alloc_line=obj.alloc_line, alloc_func="build_layer2", init_explicit=False)
                ta._imm_line = np.array(obj.imm_lines, dtype=np.int32)
                ta._caller_line = np.array(obj.caller_lines, dtype=np.int32)
                ta._func_id = np.array([get_func_id(s) for s in obj.funcs], dtype=np.int16)
                ta._write_count = np.ones(arr.shape, dtype=np.int32)
                ta._init_explicit = True
                return ta
            return TracedArray(arr, alloc_line=line, alloc_func=fn, init_explicit=True)
        return arr

    def savez_compressed(self, file, *args, **kwds):
        self.saved_path = str(file)
        plain = {}
        for k, v in kwds.items():
            if isinstance(v, TracedArray):
                v._frozen = True
            self.saved_tensors[k] = v
            plain[k] = np.array(v, copy=True)  # plain ndarray, exact dtype/shape/bytes
        return self._np.savez_compressed(file, *args, **plain)


class ListInstrumentor(ast.NodeTransformer):
    """Wrap the 5 list initializers in build_layer2 with TracedList while preserving exact lineno."""
    TARGETS = {
        "ptr": "l2_ptr",
        "dst_list": "l2_dst",
        "plane_list": "l2_plane",
        "ray_list": "l2_ray",
        "mflag_list": "l2_mflag",
    }

    def visit_Assign(self, node: ast.Assign):
        if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in self.TARGETS and isinstance(node.value, ast.List):
                call = ast.Call(
                    func=ast.Name(id="_TRACED_LIST", ctx=ast.Load()),
                    args=[
                        ast.Constant(value=self.TARGETS[name]),
                        node.value,
                        ast.Constant(value=node.lineno),
                    ],
                    keywords=[],
                )
                ast.copy_location(call, node.value)
                ast.fix_missing_locations(call)
                # Ensure every new node has exact original lineno
                for sub in ast.walk(call):
                    if hasattr(sub, "lineno"):
                        sub.lineno = node.lineno
                node.value = call
        return node


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    return sha256_bytes(p.read_bytes())


# ---------------------------------------------------------------------------
# Concept dictionaries derived STRICTLY from make_weights.py comments/identifiers
# ---------------------------------------------------------------------------
LIN_COL_CONCEPTS = {
    0: ("L1A_psqt_mat", "MG material+PSQT (MAT_MG + psqt_mg)"),
    1: ("L1A_psqt_mat", "EG material+PSQT (MAT_EG + psqt_eg)"),
    2: ("L1A_phase_counts", "phase (PHASE_W)"),
    3: ("L1A_phase_counts", "piece count WP (U_WP)"),
    4: ("L1A_phase_counts", "piece count WN (U_WN)"),
    5: ("L1A_phase_counts", "piece count WB (U_WB)"),
    6: ("L1A_phase_counts", "piece count WR (U_WR)"),
    7: ("L1A_phase_counts", "piece count WQ (U_WQ)"),
    8: ("L1A_phase_counts", "piece count BP (U_BP)"),
    9: ("L1A_phase_counts", "piece count BN (U_BN)"),
    10: ("L1A_phase_counts", "piece count BB (U_BB)"),
    11: ("L1A_phase_counts", "piece count BR (U_BR)"),
    12: ("L1A_phase_counts", "piece count BQ (U_BQ)"),
    13: ("L1A_phase_counts", "bishop color count WBl (U_WBL)"),
    14: ("L1A_phase_counts", "bishop color count WBd (U_WBD)"),
    15: ("L1A_phase_counts", "bishop color count BBl (U_BBL)"),
    16: ("L1A_phase_counts", "bishop color count BBd (U_BBD)"),
    17: ("L1A_phase_counts", "non-pawn material W_npm (NPM_W)"),
    18: ("L1A_phase_counts", "non-pawn material B_npm (NPM_W)"),
    19: ("L1A_phase_counts", "center-weighted pawn square color W light (U_WPL)"),
    20: ("L1A_phase_counts", "center-weighted pawn square color W dark (U_WPD)"),
    21: ("L1A_phase_counts", "center-weighted pawn square color B light (U_BPL)"),
    22: ("L1A_phase_counts", "center-weighted pawn square color B dark (U_BPD)"),
    23: ("L1A_phase_counts", "central pawns c-f ranks 3..6 (U_CPAWNS)"),
}

PSQ_CH_CONCEPTS = {
    0: ("L1C_pawn_spatial", "att_WP (White pawn attacks)"),
    1: ("L1C_pawn_spatial", "att_BP (Black pawn attacks)"),
    2: ("L1C_pawn_spatial", "att2_WP (White double pawn attacks)"),
    3: ("L1C_pawn_spatial", "att2_BP (Black double pawn attacks)"),
    4: ("L1C_pawn_spatial", "passer_W (White passed pawn spatial plane)"),
    5: ("L1C_pawn_spatial", "passer_B (Black passed pawn spatial plane)"),
    6: ("L1C_pawn_spatial", "passer_stop_W (ranks 4..7 stop square)"),
    7: ("L1C_pawn_spatial", "passer_stop_B (ranks 4..7 stop square)"),
    8: ("L1C_pawn_spatial", "outpost_W (ranks 4..6, files b..g)"),
    9: ("L1C_pawn_spatial", "outpost_B (ranks 4..6, files b..g)"),
    10: ("L1C_pawn_spatial", "no_WP_file (no White pawn on file)"),
    11: ("L1C_pawn_spatial", "no_BP_file (no Black pawn on file)"),
    12: ("L1C_pawn_spatial", "low_WP (rank 2..3 or blocked by pawn ahead)"),
    13: ("L1C_pawn_spatial", "low_BP (rank 2..3 or blocked by pawn ahead)"),
    14: ("L1C_pawn_spatial", "adv_passer_stop_W (ranks 6..7 stop square)"),
    15: ("L1C_pawn_spatial", "adv_passer_stop_B (ranks 6..7 stop square)"),
}


def pstruct_unit_concept(u: int) -> tuple[str, str]:
    if 0 <= u < 96:
        return ("L1C_pawn_struct", "1. Passed Pawns (PASS_MG/PASS_EG/EDGE_BONUS)")
    if 96 <= u < 160:
        return ("L1C_pawn_struct", "2. Protected Passed Pawns (PPASS_MG/PPASS_EG)")
    if 160 <= u < 240:
        return ("L1C_pawn_struct", "3. Connected (Pawn-Defended) Pawns (CONN_MG/CONN_EG)")
    if 240 <= u < 296:
        return ("L1C_pawn_struct", "4. Pawn Phalanx (PHAL_MG/PHAL_EG)")
    if 296 <= u < 352:
        return ("L1C_pawn_struct", "5. Connected Passed Pawns (CPASS_MG/CPASS_EG)")
    if 352 <= u < 416:
        return ("L1C_pawn_struct", "6. Backward Pawns")
    if 416 <= u < 464:
        sub = (u - 416) % 6
        if sub < 2:
            return ("L1C_pawn_struct", "7a. Isolated Pawns")
        elif sub < 4:
            return ("L1C_pawn_struct", "7b. Doubled Pawns")
        else:
            return ("L1C_pawn_struct", "7c. Doubled-Isolated Pawns")
    if 464 <= u < 496:
        return ("L1C_pawn_struct", "8. Candidate Passed Pawns")
    if 496 <= u < 500:
        return ("L1C_pawn_struct", "9a. Classical Center Duos (d4+e4, c4+d4)")
    if 500 <= u < 504:
        return ("L1C_pawn_struct", "9b. Wing pawn counts (cols 2..5: QS a-c / KS f-h)")
    return ("L1C_pawn_struct", "9c. Wing passed pawn indicators (cols 6..9: a-b / g-h)")


def king_unit_concept(u: int) -> tuple[str, str]:
    if u == 0:
        return ("L1D_king_perspective", "Unit 0: k_mg_lin (Shelter, Storm, Enemy Tropism, Own Defenders)")
    if u == 1:
        return ("L1D_king_perspective", "Unit 1: k_eg_lin (Endgame King Proximity to Pawns)")
    if u == 2:
        return ("L1D_king_perspective", "Unit 2: k_mopup (drives enemy king to corner & brings own king close)")
    if u == 3:
        return ("L1D_king_perspective", "Unit 3: k_shelter_weak (feeds Layer 4 Quadratic King Safety)")
    if u == 4:
        return ("L1D_king_perspective", "Unit 4: k_pawn_storm (enemy pawns advancing on king's 3 files)")
    if u == 5:
        return ("L1D_king_perspective", "Unit 5: k_opp_castling (opposite-side castling)")
    if u == 6:
        return ("L1D_king_perspective", "Unit 6: k_uncastled_center (uncastled / exposed center king)")
    if u == 7:
        return ("L1D_king_perspective", "Unit 7: k_back_rank (king trapped on rank 1 behind 3 pawns on rank 2)")
    if 8 <= u <= 10:
        return ("L1D_king_perspective", "Units 8..10: Missing own pawn on king's 3 files")
    if 11 <= u <= 13:
        return ("L1D_king_perspective", "Units 11..13: Enemy heavy piece on open/semi-open king file")
    if u == 14:
        return ("L1D_king_perspective", "Unit 14: Broken fianchetto hole (g3 without g2 & without WB on g2)")
    if u == 15:
        return ("L1D_king_perspective", "Unit 15: Intact 3-pawn shield bonus (f2+g2+h2 or f2+g2+h3)")
    if 16 <= u <= 23:
        return ("L1D_king_perspective", "Units 16..23: Own passed pawn on ranks 5..6 + own king closeness")
    if 24 <= u <= 31:
        return ("L1D_king_perspective", "Units 24..31: Own passed pawn on rank 7 + own king closeness")
    if 32 <= u <= 39:
        return ("L1D_king_perspective", "Units 32..39: Enemy advanced passer outside own king square (rule of square)")
    return ("L1D_king_perspective", "Units 40..47: Enemy advanced passer + own king distance penalty")


L2_CALLER_CONCEPTS = {
    1106: ("L2_ray_edges", "Knight attack & mobility edges (att_WN/att_BN)"),
    1111: ("L2_ray_edges", "Bishop diagonal ray attack & mobility edges (att_WB/att_BB)"),
    1116: ("L2_ray_edges", "Rook orthogonal ray attack & mobility edges (att_WR/att_BR)"),
    1121: ("L2_ray_edges", "Queen orth+diag ray attack & mobility edges (att_WQ/att_BQ)"),
    1126: ("L2_ray_edges", "WK king attacks (plane 4: att_WK)"),
    1129: ("L2_ray_edges", "WK orthogonal check rays (plane 12: chk_orth_on_WK)"),
    1132: ("L2_ray_edges", "WK diagonal check rays (plane 13: chk_diag_on_WK)"),
    1134: ("L2_ray_edges", "WK knight check targets (plane 15: chk_N_on_WK)"),
    1136: ("L2_ray_edges", "WK extended king ring (plane 17: kring_W)"),
    1141: ("L2_ray_edges", "BK king attacks (plane 9: att_BK)"),
    1144: ("L2_ray_edges", "BK orthogonal check rays (plane 10: chk_orth_on_BK)"),
    1147: ("L2_ray_edges", "BK diagonal check rays (plane 11: chk_diag_on_BK)"),
    1149: ("L2_ray_edges", "BK knight check targets (plane 14: chk_N_on_BK)"),
    1151: ("L2_ray_edges", "BK extended king ring (plane 16: kring_B)"),
}

MOB_SLOT_NAMES = ["WN", "WB", "WR", "WQ", "BN", "BB", "BR", "BQ"]

Z_CONST_NAMES = [
    "Z_CENTER_W (ranks 2..4, files c..f)",
    "Z_CENTER_B (ranks 5..7, files c..f)",
    "Z_RANK7_W (rank 7)",
    "Z_RANK2_B (rank 2)",
    "Z_CENTER4 (d4, e4, d5, e5)",
]

W3A_ROW_NAMES = [
    "Z_OCC_W", "Z_OCC_B", "Z_OCC_ALL",
    "Z_W_NONPAWN", "Z_B_NONPAWN",
    "Z_W_MINOR", "Z_B_MINOR",
    "Z_ATT_W_MINOR", "Z_ATT_B_MINOR",
    "Z_ATT_W_NONK", "Z_ATT_B_NONK",
    "Z_CHK_Q_BK", "Z_CHK_Q_WK",
    "Z_W_HEAVY", "Z_B_HEAVY",
    "Z_ATT_W_DEF", "Z_ATT_B_DEF",
    "Z_ATT_W_ORTH", "Z_ATT_W_DIAG", "Z_ATT_B_ORTH", "Z_ATT_B_DIAG",
    "Z_UNUSED_76 (unused padding row)",
]

W3B_PAIR_CONCEPTS = {
    0: ("L3_threats", "Pair 0: Hanging enemy non-pawn piece"),
    1: ("L3_threats", "Pair 1: Pawn threat on enemy minor"),
    2: ("L3_threats", "Pair 2: Pawn threat on enemy rook"),
    3: ("L3_threats", "Pair 3: Pawn threat on enemy queen"),
    4: ("L3_threats", "Pair 4: Minor threat on enemy rook"),
    5: ("L3_threats", "Pair 5: Minor threat on enemy queen"),
    6: ("L3_threats", "Pair 6: Rook threat on enemy queen"),
    7: ("L3_threats", "Pair 7: Minor threat on enemy minor not pawn-defended"),
    8: ("L3_threats", "Pair 8: Rook threat on enemy minor not pawn-defended & not twice-defended"),
    9: ("L3_threats", "Pair 9: King threat on undefended enemy piece/pawn"),
    10: ("L3_threats", "Pair 10: Twice-attacked enemy non-pawn not pawn-defended & not twice-defended"),
    11: ("L3_threats", "Pair 11: Hanging enemy pawn"),
    12: ("L3_king_zone", "Pair 12: Knight attacking enemy king ring"),
    13: ("L3_king_zone", "Pair 13: Bishop attacking enemy king ring"),
    14: ("L3_king_zone", "Pair 14: Rook attacking enemy king ring"),
    15: ("L3_king_zone", "Pair 15: Queen attacking enemy king ring"),
    16: ("L3_king_zone", "Pair 16: Weak enemy king-ring square (defended only by king or undefended)"),
    17: ("L3_king_zone", "Pair 17: Safe Knight check"),
    18: ("L3_king_zone", "Pair 18: Safe Bishop check"),
    19: ("L3_king_zone", "Pair 19: Safe Rook check"),
    20: ("L3_king_zone", "Pair 20: Safe Queen check"),
    21: ("L3_king_zone", "Pair 21: Contact / Supported Safe Queen Check"),
    22: ("L3_king_zone", "Pair 22: Supported Safe Rook Check"),
    23: ("L3_king_zone", "Pair 23: Own king-ring defenders (pawn+minor)"),
    24: ("L3_positional", "Pair 24: Knight on exact outpost"),
    25: ("L3_positional", "Pair 25: Bishop on exact outpost"),
    26: ("L3_positional", "Pair 26: Pawn-protected minor"),
    27: ("L3_positional", "Pair 27: Rook on semi-open file"),
    28: ("L3_positional", "Pair 28: Rook on open file"),
    29: ("L3_positional", "Pair 29: Rook battery (own rook defending own rook/queen)"),
    30: ("L3_positional", "Pair 30: Rook on 7th rank"),
    31: ("L3_positional", "Pair 31: Passed pawn blocked on stop square"),
    32: ("L3_positional", "Pair 32: Passed pawn stop square safe & controlled by us"),
    33: ("L3_positional", "Pair 33: Passed pawn stop square controlled by enemy"),
    34: ("L3_positional", "Pair 34: Advanced (6th/7th) passed pawn stop square safe & unblocked"),
    35: ("L3_positional", "Pair 35: Space control (safe central squares controlled by us)"),
    36: ("L3_positional", "Pair 36: Rook supporting own passed pawn on unobstructed ray"),
    37: ("L3_positional", "Pair 37: Rook attacking enemy passed pawn on unobstructed ray"),
    38: ("L3_positional", "Pair 38: Queen on semi-open file"),
    39: ("L3_threats", "Pair 39: Minor attacking enemy pawn undefended by pawns"),
    40: ("L3_threats", "Pair 40: Orthogonal pin / king-line alignment on enemy non-pawn"),
    41: ("L3_threats", "Pair 41: Diagonal pin / king-line alignment on enemy non-pawn"),
    42: ("L3_threats", "Pair 42: Restricted enemy non-pawn (attacked, defended, not pawn-defended)"),
    43: ("L3_threats", "Pair 43: Weak enemy pawn on semi-open file"),
    44: ("L3_positional", "Pair 44: Active bishop controlling central 4 squares (d4,e4,d5,e5)"),
    45: ("L3_threats", "Pair 45: Rook attacking enemy pawn undefended by pawns"),
}


def glu_unit_concept(u: int) -> tuple[str, str]:
    # Exact allocation order in build_layer4() lines 1630..1979
    if 0 <= u < 10:
        sub = u % 5
        side = "White king victim" if u < 5 else "Black king victim"
        names = [
            f"1a. Quadratic King Safety (primary, {side})",
            f"1b. Quadratic King Safety (high-threshold bias_shift=-0.32, {side})",
            f"1c. King Danger * Attacker Queen+NPM ({side})",
            f"1d. Opposite-Castling Pawn Storm ({side})",
            f"1e. Capped Safe-Check GLU ({side})",
        ]
        return ("L4_king_safety_glu", names[sub])
    if 10 <= u < 12:
        return ("L4_imbalances_glu", "2a. Bishop Pair (MG +36, EG +56)")
    if 12 <= u < 14:
        return ("L4_imbalances_glu", "2b. Bishop Pair Bonus in Open Positions")
    if 14 <= u < 16:
        return ("L4_imbalances_glu", "2c. Knights love closed positions")
    if 16 <= u < 18:
        return ("L4_imbalances_glu", "2d. Rooks love open positions")
    if 18 <= u < 20:
        return ("L4_imbalances_glu", "2e. Redundant Rook Pair penalty")
    if 20 <= u < 22:
        return ("L4_imbalances_glu", "2f. Redundant Knight Pair penalty")
    if 22 <= u < 24:
        return ("L4_imbalances_glu", "2g. Two Rooks vs Queen bonus")
    if 24 <= u < 26:
        return ("L4_synergies_glu", "3a. Space * Piece Count")
    if 26 <= u < 30:
        return ("L4_synergies_glu", "3b. Outside Passed Pawn (QS/KS)")
    if 30 <= u < 32:
        return ("L4_synergies_glu", "3c. Endgame Mop-Up")
    if 32 <= u < 34:
        return ("L4_synergies_glu", "3d. Rook on 7th Rank Extra Synergy")
    if 34 <= u < 36:
        return ("L4_synergies_glu", "3e. Double-Rook Battery on Open File")
    if 36 <= u < 40:
        if (u - 36) % 2 == 0:
            return ("L4_synergies_glu", "3f. STM-Gated Immediate Hanging Piece Bonus")
        return ("L4_synergies_glu", "3g. STM-Gated Immediate Pawn-Threat Bonus")
    if 40 <= u < 44:
        if (u - 40) % 2 == 0:
            return ("L4_synergies_glu", "3h. TRUE Double-Hanging (>=2 hanging pieces)")
        return ("L4_synergies_glu", "3i. TRUE Pawn Fork (>=2 pieces attacked by pawns)")
    if 44 <= u < 46:
        return ("L4_synergies_glu", "3j. EXACT Rule of the Square (my_npm == 0)")
    if u == 46:
        return ("L4_scale_gate", "4a. Insufficient Material (0 pawns, both npm <= 3 -> scale=0)")
    if 47 <= u < 49:
        return ("L4_scale_gate", "4b. KNN vs K -> scale=0")
    if 49 <= u < 53:
        return ("L4_scale_gate", "4c. Pure OCB (-0.32) + OCB low phase (-0.16)")
    if u == 53:
        return ("L4_scale_gate", "4d. Zero pawns both sides with |W_npm-B_npm|<=3 -> scale-=0.25")
    if 54 <= u < 56:
        return ("L4_scale_gate", "4e-f. Zero pawns for leading side (2<=diff<=3) -> scale-=0.40")
    if u == 56:
        return ("L4_scale_gate", "4g. Pure R vs R endgame with <=1 pawn total -> scale-=0.22")
    if u == 57:
        return ("L4_scale_gate", "4h. 50-Move Rule Smooth Decay")
    if 58 <= u < 60:
        return ("L4_king_safety_glu", "4i. Back-Rank Mate Vulnerability")
    if 60 <= u < 64:
        return ("L4_imbalances_glu", "4j. Exact Bad Bishop Penalty")
    if 64 <= u < 68:
        return ("L4_imbalances_glu", "4k. Good Bishop Targets")
    if 68 <= u < 72:
        return ("L4_imbalances_glu", "4l. Center-Closedness Synergies (Knights closed / Bishops open)")
    if 72 <= u < 74:
        return ("L4_imbalances_glu", "4m. Queen + Knight Synergy")
    if 74 <= u < 76:
        return ("L4_imbalances_glu", "4n. Two-Wing Endgame Bishop Advantage")
    return ("L4_unused_padding", "Unused H4_DIM padding slots (units 76..95)")


def w_out_lin_col_concept(col: int) -> tuple[str, str]:
    if col in (0, 1):
        return ("L4_out_lin", "Linear skip pass-through: MG/EG material+PSQT (U_MG_LIN/U_EG_LIN)")
    if col in (24, 25):
        return ("L4_out_lin", "Linear skip pass-through: Pawn structure MG/EG (U_PAWN_MG/EG)")
    if col in (158, 159):
        return ("L4_out_lin", "Linear skip pass-through: Mobility MG/EG (U_MOB_MG/EG)")
    if col in (160, 161):
        return ("L4_out_lin", "Linear skip pass-through: King-perspective MG/EG (U_K_MG/EG)")
    if col == 152:
        return ("L4_out_lin", "Tempo (+16 MG / +9 EG for STM)")
    if 153 <= col <= 156:
        return ("L4_out_lin", "Castling rights MG flexibility bonus (WK/WQ/BK/BQ)")
    if 60 <= col < 152:
        pair_idx = (col - 60) // 2
        blk, nm = W3B_PAIR_CONCEPTS[pair_idx]
        if blk == "L3_threats":
            return ("L4_out_lin", f"Linear readout: {nm}")
        elif blk == "L3_positional":
            return ("L4_out_lin", f"Linear readout: {nm}")
        else:
            return ("L4_out_lin", f"Unused linear skip slot (fed to GLU): {nm}")
    return ("L4_out_lin", "Unused linear skip slot (untouched zero default)")


def run_traced_generator() -> tuple[dict[str, TracedArray], str]:
    src = MAKE_WEIGHTS.read_text()
    tree = ast.parse(src, filename=str(MAKE_WEIGHTS))
    tree = ListInstrumentor().visit(tree)
    code = compile(tree, str(MAKE_WEIGHTS), "exec")

    proxy = NumpyProxy()
    orig_np = sys.modules.get("numpy")
    sys.modules["numpy"] = proxy
    ns = {
        "__name__": "__main__",
        "__file__": str(MAKE_WEIGHTS),
        "_TRACED_LIST": TracedList,
    }
    try:
        exec(code, ns)
    finally:
        if orig_np is not None:
            sys.modules["numpy"] = orig_np
    return proxy.saved_tensors, proxy.saved_path


def verify_sha256(saved_path: Path) -> dict:
    regen = json.loads(REGEN_JSON.read_text())["checks"]["neon"]
    expected_by_name = {t["name"]: t for t in regen["tensors"]}

    traced_npz = dict(np.load(saved_path, allow_pickle=False))
    ref_npz = dict(np.load(REF_NPZ, allow_pickle=False))
    shipped_npz = dict(np.load(SHIPPED_NPZ, allow_pickle=False))

    rows = []
    all_match = True
    for name in sorted(set(traced_npz) | set(ref_npz) | set(expected_by_name)):
        a = traced_npz[name]
        b = ref_npz[name]
        c = shipped_npz[name]
        h_traced = sha256_bytes(np.ascontiguousarray(a).tobytes())
        h_ref = sha256_bytes(np.ascontiguousarray(b).tobytes())
        h_ship = sha256_bytes(np.ascontiguousarray(c).tobytes())
        h_exp = expected_by_name[name]["sha256"]
        ok = (
            h_traced == h_ref == h_ship == h_exp
            and a.dtype == b.dtype == c.dtype
            and list(a.shape) == list(b.shape) == list(c.shape) == expected_by_name[name]["shape"]
        )
        all_match &= ok
        rows.append({
            "name": name,
            "dtype": a.dtype.str,
            "shape": list(a.shape),
            "size": int(a.size),
            "sha256_traced": h_traced,
            "sha256_ref": h_ref,
            "sha256_shipped": h_ship,
            "sha256_regenerate_json": h_exp,
            "match": ok,
        })

    file_traced = sha256_file(saved_path)
    file_ref = sha256_file(REF_NPZ)
    file_ship = sha256_file(SHIPPED_NPZ)
    result = {
        "net": "neon-open-0029",
        "tensor_count": len(rows),
        "total_values": sum(r["size"] for r in rows),
        "all_tensors_identical": all_match,
        "file_sha256_traced": file_traced,
        "file_sha256_ref": file_ref,
        "file_sha256_shipped": file_ship,
        "file_sha256_identical": (file_traced == file_ref == file_ship),
        "tensors": rows,
    }
    (HERE / "sha256_check.json").write_text(json.dumps(result, indent=2) + "\n")
    if not all_match:
        raise RuntimeError("SHA256 MISMATCH in Neon traced rebuild! Stopping.")
    return result


def fmt_lines(lines_set: set[int]) -> str:
    s = sorted(x for x in lines_set if x > 0)
    if not s:
        return ""
    ranges = []
    st = prev = s[0]
    for x in s[1:]:
        if x == prev + 1:
            prev = x
        else:
            ranges.append(f"{st}" if st == prev else f"{st}-{prev}")
            st = prev = x
    ranges.append(f"{st}" if st == prev else f"{st}-{prev}")
    return ",".join(ranges)


def classify_slice(
    tensor_name: str,
    arr_view: np.ndarray,
    imm_view: np.ndarray,
    cal_view: np.ndarray,
    fid_view: np.ndarray,
    cnt_view: np.ndarray,
    alloc_line: int,
    alloc_func: str,
    is_padding: bool,
    is_index_tensor: bool,
):
    """Break a tensor slice into exact zero/nonzero/written categories."""
    flat_v = arr_view.ravel()
    flat_imm = imm_view.ravel()
    flat_cal = cal_view.ravel()
    flat_fid = fid_view.ravel()
    flat_cnt = cnt_view.ravel()

    written = flat_cnt > 0
    nonzero = flat_v != 0

    n_total = int(flat_v.size)
    n_nz = int(np.sum(nonzero))
    n_written = int(np.sum(written))
    n_written_nz = int(np.sum(written & nonzero))
    n_written_zero = int(np.sum(written & (~nonzero)))
    n_untouched_zero = int(np.sum((~written) & (~nonzero)))
    n_untouched_nz = int(np.sum((~written) & nonzero))
    assert n_untouched_nz == 0, f"Untouched nonzero in {tensor_name}!"
    assert n_written_nz + n_written_zero + n_untouched_zero == n_total

    imm_lines = set(int(x) for x in np.unique(flat_imm[written])) if n_written else set()
    cal_lines = set(int(x) for x in np.unique(flat_cal[written])) if n_written else set()
    funcs = set(FUNC_NAMES[int(x)] for x in np.unique(flat_fid[written])) if n_written else {alloc_func}
    if not imm_lines:
        imm_lines = {alloc_line}
        cal_lines = {alloc_line}

    if is_index_tensor:
        z_kind = "index_list"
    elif n_nz == n_total:
        z_kind = "all_nonzero"
    elif is_padding:
        z_kind = "unallocated_padding_zero"
    elif n_written == 0:
        z_kind = "untouched_default_zero"
    elif n_untouched_zero == 0 and n_written_zero > 0:
        z_kind = "explicit_written_mixed_zero"
    elif n_written_zero > 0 and n_untouched_zero > 0:
        z_kind = "mixed_explicit_and_structural_zero"
    else:
        z_kind = "sparse_structural_zero"

    return {
        "n_total": n_total,
        "n_nz": n_nz,
        "n_written": n_written,
        "n_written_nz": n_written_nz,
        "n_written_zero": n_written_zero,
        "n_untouched_zero": n_untouched_zero,
        "imm_lines": imm_lines,
        "cal_lines": cal_lines,
        "funcs": funcs,
        "zero_kind": z_kind,
    }


def build_maps(tensors: dict[str, TracedArray]):
    INDEX_TENSORS = {
        "l2_ptr", "l2_dst", "l2_plane", "l2_ray", "l2_mflag",
        "l2_cnt_group", "l2_mob_slot", "l2_mob_safe_ch",
    }

    map_rows = []
    # Aggregate per concept
    concept_agg = defaultdict(lambda: {
        "top_block": "",
        "concept": "",
        "tensors": set(),
        "units": 0,
        "weights_total": 0,
        "weights_nonzero": 0,
        "weights_written_zero": 0,
        "weights_untouched_sparse_zero": 0,
        "weights_untouched_padding_zero": 0,
        "index_entries": 0,
        "imm_lines": set(),
        "cal_lines": set(),
        "funcs": set(),
    })

    # Per-tensor zero breakdown (for the 98.4% zero accounting!)
    tensor_zero_rows = []

    def add_record(
        tname: str,
        unit_label: str,
        idx_range: str,
        info: dict,
        top_block: str,
        concept: str,
        unit_count: int = 0,
        is_padding: bool = False,
        is_index: bool = False,
    ):
        src_line_str = f"{SRC_REL}:{fmt_lines(info['imm_lines'])}"
        cal_line_str = f"{SRC_REL}:{fmt_lines(info['cal_lines'])}"
        func_str = ";".join(sorted(f for f in info["funcs"] if f))
        map_rows.append({
            "tensor": tname,
            "is_index_tensor": int(is_index),
            "unit_or_slice": unit_label,
            "index_range": idx_range,
            "count": info["n_total"],
            "nonzero_count": info["n_nz"],
            "explicit_zero_count": info["n_written_zero"],
            "untouched_zero_count": info["n_untouched_zero"],
            "zero_kind": info["zero_kind"],
            "source_file_line": src_line_str,
            "caller_file_line": cal_line_str,
            "function": func_str,
            "top_level_block": top_block,
            "concept": concept,
        })
        c = concept_agg[(top_block, concept)]
        c["top_block"] = top_block
        c["concept"] = concept
        c["tensors"].add(tname)
        c["units"] += unit_count
        if is_index:
            c["index_entries"] += info["n_total"]
        else:
            c["weights_total"] += info["n_total"]
            c["weights_nonzero"] += info["n_nz"]
            c["weights_written_zero"] += info["n_written_zero"]
            if is_padding:
                c["weights_untouched_padding_zero"] += info["n_untouched_zero"]
            else:
                c["weights_untouched_sparse_zero"] += info["n_untouched_zero"]
        c["imm_lines"].update(info["imm_lines"])
        c["cal_lines"].update(info["cal_lines"])
        c["funcs"].update(info["funcs"])

    # Helper to extract slice from TracedArray
    def sl_info(tname: str, key, is_padding: bool = False):
        ta = tensors[tname]
        return classify_slice(
            tname,
            np.asarray(ta)[key],
            ta._imm_line[key],
            ta._caller_line[key],
            ta._func_id[key],
            ta._write_count[key],
            ta._alloc_line,
            ta._alloc_func,
            is_padding=is_padding,
            is_index_tensor=(tname in INDEX_TENSORS),
        )

    # ---- 1. Layer 1A: W_lin[768, 24], b_lin[24] ----
    for col in range(24):
        blk, conc = LIN_COL_CONCEPTS[col]
        info = sl_info("W_lin", (slice(None), col))
        add_record("W_lin", f"col_{col}", f"[:, {col}]", info, blk, conc, unit_count=1)
    info = sl_info("b_lin", slice(None), is_padding=True)
    add_record("b_lin", "all_24", "[0:24]", info, "L1A_phase_counts", "Layer 1A linear skip bias (b_lin, untouched zeros)", unit_count=0, is_padding=True)

    # ---- 2. Layer 1B: W1_ray[768, 518], b1_ray[518] ----
    for idx in range(518):
        info = sl_info("W1_ray", (slice(None), idx))
        add_record("W1_ray", f"ray_{idx}", f"[:, {idx}]", info, "L1B_ray_clear", "Exact Ray-Clear Neurons (518 aligned pairs)", unit_count=1)
    info = sl_info("b1_ray", slice(None))
    add_record("b1_ray", "all_518", "[0:518]", info, "L1B_ray_clear", "Exact Ray-Clear Neurons (518 aligned pairs)", unit_count=0)

    # ---- 3. Layer 1C-spatial: W1_psq[768, 1024], b1_psq[1024] ----
    # Note: Split non-pawn input rows (640 rows: WN..WK, BN..BK) vs pawn input rows (128 rows: WP, BP)
    # to make the structural zero accounting completely explicit!
    pawn_rows = np.r_[0:64, 384:448]
    nonpawn_rows = np.r_[64:384, 448:768]
    for ch in range(16):
        blk, conc = PSQ_CH_CONCEPTS[ch]
        c0, c1 = ch * 64, (ch + 1) * 64
        info_p = sl_info("W1_psq", (pawn_rows, slice(c0, c1)))
        add_record("W1_psq", f"ch_{ch}_pawn_rows", f"[WP|BP, {c0}:{c1}]", info_p, blk, conc, unit_count=64)
        info_np = sl_info("W1_psq", (nonpawn_rows, slice(c0, c1)), is_padding=False)
        add_record("W1_psq", f"ch_{ch}_nonpawn_rows", f"[non-pawn(640), {c0}:{c1}]", info_np, blk, f"{conc} [non-pawn rows structural zero]", unit_count=0)
        info_b = sl_info("b1_psq", slice(c0, c1))
        add_record("b1_psq", f"ch_{ch}_bias", f"[{c0}:{c1}]", info_b, blk, conc, unit_count=0)

    # ---- 4. Layer 1C-struct: W1_pstruct[768, 512], b1_pstruct[512], W_pstruct_out[512, 10] ----
    # Group by unit index u = 0..511 (pawn rows vs non-pawn rows)
    for u in range(512):
        blk, conc = pstruct_unit_concept(u)
        info_p = sl_info("W1_pstruct", (pawn_rows, u))
        add_record("W1_pstruct", f"unit_{u}_pawn_rows", f"[WP|BP, {u}]", info_p, blk, conc, unit_count=1)
        info_np = sl_info("W1_pstruct", (nonpawn_rows, u))
        add_record("W1_pstruct", f"unit_{u}_nonpawn_rows", f"[non-pawn(640), {u}]", info_np, blk, f"{conc} [non-pawn rows structural zero]", unit_count=0)
        info_b = sl_info("b1_pstruct", u)
        add_record("b1_pstruct", f"unit_{u}", f"[{u}]", info_b, blk, conc, unit_count=0)
        info_o = sl_info("W_pstruct_out", (u, slice(None)))
        add_record("W_pstruct_out", f"unit_{u}", f"[{u}, 0:10]", info_o, blk, conc, unit_count=0)

    # ---- 5. Layer 1D: W1_k[32, 768, 48], b1_k[32, 48], W_k_out[48, 3] ----
    for u in range(48):
        blk, conc = king_unit_concept(u)
        info_w = sl_info("W1_k", (slice(None), slice(None), u))
        add_record("W1_k", f"unit_{u}_all_32kb", f"[0:32, 0:768, {u}]", info_w, blk, conc, unit_count=32)
        info_b = sl_info("b1_k", (slice(None), u))
        add_record("b1_k", f"unit_{u}_all_32kb", f"[0:32, {u}]", info_b, blk, conc, unit_count=0)
        info_o = sl_info("W_k_out", (u, slice(None)))
        add_record("W_k_out", f"unit_{u}", f"[{u}, 0:3]", info_o, blk, conc, unit_count=0)

    # ---- 6. Layer 2: index tensors & Concave Mobility MLP ----
    add_record("l2_cnt_group", "planes_0..17", "[0:18]", sl_info("l2_cnt_group", slice(None)),
               "L2_ray_edges", "Layer 2 attack count group per plane (0=W, 1=B, -1=other)", unit_count=18, is_index=True)
    # l2_mob_slot: split by active slots (N/B/R/Q) vs -1 sentinel (P/K)
    mob_active = np.r_[64:320, 448:704]
    mob_sentinel = np.r_[0:64, 320:448, 704:768]
    add_record("l2_mob_slot", "N_B_R_Q_slots", "[64:320,448:704]", sl_info("l2_mob_slot", mob_active),
               "L2_mobility_mlp", "Piece-to-mobility-slot mapping (WN/WB/WR/WQ/BN/BB/BR/BQ)", unit_count=0, is_index=True)
    add_record("l2_mob_slot", "P_K_sentinel", "[0:64,320:448,704:768]", sl_info("l2_mob_slot", mob_sentinel),
               "L2_mobility_mlp", "Non-mobility piece sentinel (-1 for P/K)", unit_count=0, is_index=True)
    add_record("l2_mob_safe_ch", "slots_0..7", "[0:8]", sl_info("l2_mob_safe_ch", slice(None)),
               "L2_mobility_mlp", "Safe square spatial plane index per mobility slot (0=safe_W, 1=safe_B)", unit_count=0, is_index=True)
    add_record("l2_ptr", "csr_offsets_0..768", "[0:769]", sl_info("l2_ptr", slice(None)),
               "L2_ray_edges", "CSR edge pointer per raw 768 feature", unit_count=0, is_index=True)

    # Group l2 edge arrays (l2_dst, l2_plane, l2_ray, l2_mflag) by exact caller line!
    for tname in ("l2_dst", "l2_plane", "l2_ray", "l2_mflag"):
        ta = tensors[tname]
        cals = ta._caller_line
        for cal_line in sorted(np.unique(cals).tolist()):
            mask = (cals == cal_line)
            idxs = np.flatnonzero(mask)
            blk, conc = L2_CALLER_CONCEPTS[int(cal_line)]
            info = sl_info(tname, mask)
            idx_range = f"{len(idxs)} edges ({idxs[0]}..{idxs[-1]})"
            add_record(tname, f"caller_L{cal_line}", idx_range, info, blk, conc,
                       unit_count=(len(idxs) if tname == "l2_dst" else 0), is_index=True)

    # Concave mobility MLP weights
    for sl in range(8):
        pname = MOB_SLOT_NAMES[sl]
        conc = f"3-Segment Concave Mobility MLP ({pname})"
        for tname in ("W_mob_1", "b_mob_1", "W_mob_mg", "b_mob_mg", "W_mob_eg", "b_mob_eg"):
            ta = tensors[tname]
            key = (sl, slice(None)) if ta.ndim == 2 else sl
            rng = f"[{sl}, 0:3]" if ta.ndim == 2 else f"[{sl}]"
            add_record(tname, f"slot_{sl}_{pname}", rng, sl_info(tname, key),
                       "L2_mobility_mlp", conc, unit_count=(3 if tname == "W_mob_1" else 0))

    # ---- 7. Layer 3: Z_const, W_safe, b_safe, W3a, b3a, W3b, b3b ----
    for ch in range(5):
        add_record("Z_const", f"ch_{ch}", f"[{ch}, 0:64]", sl_info("Z_const", (ch, slice(None))),
                   "L3_positional", f"Static spatial mask: {Z_CONST_NAMES[ch]}", unit_count=1)
    add_record("W_safe", "safe_W_row0", "[0, 0:28]", sl_info("W_safe", (0, slice(None))),
               "L2_mobility_mlp", "Pre-L2 safe_W 1x1 conv (1 - att_BP - WK - WQ - low_WP)", unit_count=1)
    add_record("W_safe", "safe_B_row1", "[1, 0:28]", sl_info("W_safe", (1, slice(None))),
               "L2_mobility_mlp", "Pre-L2 safe_B 1x1 conv (1 - att_WP - BK - BQ - low_BP)", unit_count=1)
    add_record("b_safe", "safe_W_B", "[0:2]", sl_info("b_safe", slice(None)),
               "L2_mobility_mlp", "Pre-L2 safe_W & safe_B bias (+1)", unit_count=0)

    for row in range(22):
        is_pad = (row == 21)
        blk = "L3_unused_padding" if is_pad else "L3_derived_3a"
        conc = f"Stage 3A derived OR-channel {55+row}: {W3A_ROW_NAMES[row]}"
        add_record("W3a", f"row_{row}", f"[{row}, 0:55]", sl_info("W3a", (row, slice(None)), is_padding=is_pad),
                   blk, conc, unit_count=(0 if is_pad else 1), is_padding=is_pad)
        add_record("b3a", f"row_{row}", f"[{row}]", sl_info("b3a", row, is_padding=is_pad),
                   blk, conc, unit_count=0, is_padding=is_pad)

    for pair_idx in range(46):
        blk, conc = W3B_PAIR_CONCEPTS[pair_idx]
        r0, r1 = pair_idx * 2, pair_idx * 2 + 2
        add_record("W3b", f"pair_{pair_idx}_rows_{r0}_{r1-1}", f"[{r0}:{r1}, 0:77]",
                   sl_info("W3b", (slice(r0, r1), slice(None))), blk, conc, unit_count=2)
        add_record("b3b", f"pair_{pair_idx}_rows_{r0}_{r1-1}", f"[{r0}:{r1}]",
                   sl_info("b3b", slice(r0, r1)), blk, conc, unit_count=0)

    # ---- 8. Layer 4: W_out_lin, b_out_lin, W4a, b4a, W4b, b4b, W4_out, b4_out ----
    for col in range(162):
        blk, conc = w_out_lin_col_concept(col)
        ta = tensors["W_out_lin"]
        is_pad = (np.sum(ta._write_count[:, col]) == 0)
        add_record("W_out_lin", f"col_{col}", f"[0:2, {col}]",
                   sl_info("W_out_lin", (slice(None), col), is_padding=is_pad),
                   blk, conc, unit_count=(0 if is_pad else 1), is_padding=is_pad)
    add_record("b_out_lin", "mg_eg_tempo_bias", "[0:2]", sl_info("b_out_lin", slice(None)),
               "L4_out_lin", "Tempo (-16 MG / -9 EG bias centering STM)", unit_count=0)

    for u in range(96):
        blk, conc = glu_unit_concept(u)
        is_pad = (u >= 76)
        add_record("W4a", f"glu_{u}", f"[{u}, 0:162]", sl_info("W4a", (u, slice(None)), is_padding=is_pad),
                   blk, conc, unit_count=(0 if is_pad else 1), is_padding=is_pad)
        add_record("b4a", f"glu_{u}", f"[{u}]", sl_info("b4a", u, is_padding=is_pad),
                   blk, conc, unit_count=0, is_padding=is_pad)
        add_record("W4b", f"glu_{u}", f"[{u}, 0:162]", sl_info("W4b", (u, slice(None)), is_padding=is_pad),
                   blk, conc, unit_count=0, is_padding=is_pad)
        add_record("b4b", f"glu_{u}", f"[{u}]", sl_info("b4b", u, is_padding=is_pad),
                   blk, conc, unit_count=0, is_padding=is_pad)
        add_record("W4_out", f"glu_{u}", f"[0:3, {u}]", sl_info("W4_out", (slice(None), u), is_padding=is_pad),
                   blk, conc, unit_count=0, is_padding=is_pad)
    add_record("b4_out", "mg_eg_scale_bias", "[0:3]", sl_info("b4_out", slice(None)),
               "L4_scale_gate", "Layer 4 output bias [mg=0.0, eg=0.0, scale_base=1.0]", unit_count=0)

    # ---- Sanity check: map_rows partitions ALL 2,876,052 values with ZERO gap/overlap ----
    total_mapped = sum(r["count"] for r in map_rows)
    total_actual = sum(int(v.size) for v in tensors.values())
    assert total_mapped == total_actual == 2876052, f"Mismatch: {total_mapped} vs {total_actual}"

    # Verify per-tensor exact counts
    by_t = defaultdict(int)
    by_t_nz = defaultdict(int)
    for r in map_rows:
        by_t[r["tensor"]] += r["count"]
        by_t_nz[r["tensor"]] += r["nonzero_count"]
    for tname, ta in tensors.items():
        assert by_t[tname] == ta.size, f"Tensor {tname} count mismatch {by_t[tname]} != {ta.size}"
        assert by_t_nz[tname] == int(np.count_nonzero(np.asarray(ta))), f"Tensor {tname} nz mismatch"

    # ---- Build exact 98.4% zero accounting per weight tensor ----
    # Subdivide untouched zeros into:
    #   (1) structural_zero_nonpawn_rows (W1_psq/W1_pstruct 10 non-pawn piece types)
    #   (2) structural_zero_sparse_connectivity (within active units/rows, irrelevant sq/channel = 0)
    #   (3) unallocated_padding_zero (unused H4_DIM 76..95, Z_UNUSED_76, unused W_out_lin cols, b_lin)
    #   (4) explicit_written_zero (code explicitly wrote 0 via assignment/formula/rounding)
    by_t_map = defaultdict(list)
    for r in map_rows:
        by_t_map[r["tensor"]].append(r)

    tot_w = tot_nz = tot_exp0 = tot_nonpawn0 = tot_sparse0 = tot_pad0 = 0
    explicit_zero_sites = defaultdict(int)  # (tensor, imm_line, caller_line, func) -> count

    for tname in sorted(tensors.keys()):
        is_idx = tname in INDEX_TENSORS
        ta = tensors[tname]
        arr = np.asarray(ta)
        if not is_idx:
            # Find exact explicit-zero write sites
            ez_mask = (ta._write_count > 0) & (arr == 0)
            if np.any(ez_mask):
                for imm_l, cal_l, fid in zip(
                    ta._imm_line[ez_mask].tolist(),
                    ta._caller_line[ez_mask].tolist(),
                    ta._func_id[ez_mask].tolist(),
                ):
                    explicit_zero_sites[(tname, imm_l, cal_l, FUNC_NAMES[fid])] += 1

        t_size = int(arr.size)
        t_nz = int(np.count_nonzero(arr))
        t_exp0 = sum(r["explicit_zero_count"] for r in by_t_map[tname])
        t_nonpawn0 = sum(
            r["untouched_zero_count"] for r in by_t_map[tname]
            if "nonpawn_rows" in r["unit_or_slice"]
        )
        t_pad0 = sum(
            r["untouched_zero_count"] for r in by_t_map[tname]
            if r["zero_kind"] == "unallocated_padding_zero"
        )
        t_sparse0 = sum(
            r["untouched_zero_count"] for r in by_t_map[tname]
            if r["zero_kind"] != "unallocated_padding_zero" and "nonpawn_rows" not in r["unit_or_slice"]
        )
        assert t_nz + t_exp0 + t_nonpawn0 + t_pad0 + t_sparse0 == t_size

        tensor_zero_rows.append({
            "tensor": tname,
            "kind": "index_list" if is_idx else "weight_tensor",
            "dtype": arr.dtype.str,
            "shape": "x".join(str(x) for x in arr.shape),
            "total": t_size,
            "nonzero": t_nz,
            "zero_total": t_size - t_nz,
            "zero_pct": round(100.0 * (t_size - t_nz) / t_size, 4),
            "explicit_written_zero": t_exp0,
            "structural_zero_nonpawn_rows": t_nonpawn0,
            "structural_zero_sparse_conn": t_sparse0,
            "unallocated_padding_zero": t_pad0,
            "alloc_file_line": f"{SRC_REL}:{ta._alloc_line}",
            "alloc_function": ta._alloc_func,
        })
        if not is_idx:
            tot_w += t_size
            tot_nz += t_nz
            tot_exp0 += t_exp0
            tot_nonpawn0 += t_nonpawn0
            tot_sparse0 += t_sparse0
            tot_pad0 += t_pad0

    # ---- Write map.csv ----
    map_fields = [
        "tensor", "is_index_tensor", "unit_or_slice", "index_range",
        "count", "nonzero_count", "explicit_zero_count", "untouched_zero_count",
        "zero_kind", "source_file_line", "caller_file_line", "function",
        "top_level_block", "concept",
    ]
    with open(HERE / "map.csv", "w", newline="") as f:
        w = csv.DictWriter(f, lineterminator='\n', fieldnames=map_fields)
        w.writeheader()
        w.writerows(map_rows)

    # ---- Write concepts.csv ----
    # Roll up non-pawn structural zero rows into their parent concept? Wait: let's keep
    # concepts.csv clean by aggregating on (top_block, base_concept) where base_concept strips
    # " [non-pawn rows structural zero]" so every concept shows its full tensor slice AND exact nonzero!
    clean_concepts = defaultdict(lambda: {
        "top_level_block": "",
        "concept": "",
        "units": 0,
        "weights": 0,
        "nonzero_weights": 0,
        "explicit_zero_weights": 0,
        "untouched_sparse_zeros": 0,
        "untouched_padding_zeros": 0,
        "index_entries": 0,
        "tensors": set(),
        "imm_lines": set(),
        "cal_lines": set(),
        "funcs": set(),
    })
    for (_, _), c in concept_agg.items():
        base_conc = c["concept"].replace(" [non-pawn rows structural zero]", "")
        k = (c["top_block"], base_conc)
        dst = clean_concepts[k]
        dst["top_level_block"] = c["top_block"]
        dst["concept"] = base_conc
        dst["units"] += c["units"]
        dst["weights"] += c["weights_total"]
        dst["nonzero_weights"] += c["weights_nonzero"]
        dst["explicit_zero_weights"] += c["weights_written_zero"]
        dst["untouched_sparse_zeros"] += c["weights_untouched_sparse_zero"]
        dst["untouched_padding_zeros"] += c["weights_untouched_padding_zero"]
        dst["index_entries"] += c["index_entries"]
        dst["tensors"].update(c["tensors"])
        dst["imm_lines"].update(c["imm_lines"])
        dst["cal_lines"].update(c["cal_lines"])
        dst["funcs"].update(c["funcs"])

    concept_fields = [
        "top_level_block", "concept", "units", "weights", "nonzero_weights",
        "explicit_zero_weights", "untouched_sparse_zeros", "untouched_padding_zeros",
        "index_entries", "tensors", "source_lines", "caller_lines", "functions",
    ]
    concept_rows = []
    for k in sorted(clean_concepts.keys()):
        d = clean_concepts[k]
        concept_rows.append({
            "top_level_block": d["top_level_block"],
            "concept": d["concept"],
            "units": d["units"],
            "weights": d["weights"],
            "nonzero_weights": d["nonzero_weights"],
            "explicit_zero_weights": d["explicit_zero_weights"],
            "untouched_sparse_zeros": d["untouched_sparse_zeros"],
            "untouched_padding_zeros": d["untouched_padding_zeros"],
            "index_entries": d["index_entries"],
            "tensors": ";".join(sorted(d["tensors"])),
            "source_lines": f"{SRC_REL}:{fmt_lines(d['imm_lines'])}",
            "caller_lines": f"{SRC_REL}:{fmt_lines(d['cal_lines'])}",
            "functions": ";".join(sorted(f for f in d["funcs"] if f)),
        })
    with open(HERE / "concepts.csv", "w", newline="") as f:
        w = csv.DictWriter(f, lineterminator='\n', fieldnames=concept_fields)
        w.writeheader()
        w.writerows(concept_rows)

    # ---- Write zeros_accounting.csv ----
    zero_fields = [
        "tensor", "kind", "dtype", "shape", "total", "nonzero", "zero_total", "zero_pct",
        "explicit_written_zero", "structural_zero_nonpawn_rows",
        "structural_zero_sparse_conn", "unallocated_padding_zero",
        "alloc_file_line", "alloc_function",
    ]
    with open(HERE / "zeros_accounting.csv", "w", newline="") as f:
        w = csv.DictWriter(f, lineterminator='\n', fieldnames=zero_fields)
        w.writeheader()
        w.writerows(tensor_zero_rows)

    # Explicit zero write sites CSV
    ez_rows = []
    for (tname, imm_l, cal_l, fn), cnt in sorted(explicit_zero_sites.items(), key=lambda kv: (-kv[1], kv[0])):
        ez_rows.append({
            "tensor": tname,
            "count": cnt,
            "source_file_line": f"{SRC_REL}:{imm_l}",
            "caller_file_line": f"{SRC_REL}:{cal_l}",
            "function": fn,
        })
    with open(HERE / "explicit_zero_sites.csv", "w", newline="") as f:
        w = csv.DictWriter(f, lineterminator='\n', fieldnames=["tensor", "count", "source_file_line", "caller_file_line", "function"])
        w.writeheader()
        w.writerows(ez_rows)

    # Top-level block rollup
    block_summary = defaultdict(lambda: {
        "units": 0, "weights": 0, "nonzero": 0, "index_entries": 0,
        "explicit_zero": 0, "sparse_zero": 0, "padding_zero": 0, "lines": set(), "tensors": set(),
    })
    for d in clean_concepts.values():
        b = block_summary[d["top_level_block"]]
        b["units"] += d["units"]
        b["weights"] += d["weights"]
        b["nonzero"] += d["nonzero_weights"]
        b["index_entries"] += d["index_entries"]
        b["explicit_zero"] += d["explicit_zero_weights"]
        b["sparse_zero"] += d["untouched_sparse_zeros"]
        b["padding_zero"] += d["untouched_padding_zeros"]
        b["lines"].update(d["cal_lines"])
        b["tensors"].update(d["tensors"])

    # Also check multi-write cells
    multi_summary = {}
    for tname, ta in tensors.items():
        if ta._multi_sites:
            multi_summary[tname] = len(ta._multi_sites)

    summary = {
        "net": "neon-open-0029",
        "total_tensors": len(tensors),
        "total_values_all_41_tensors": total_actual,
        "weight_tensors_count": 33,
        "weight_values_total": tot_w,
        "weight_values_nonzero": tot_nz,
        "weight_values_zero_total": tot_w - tot_nz,
        "weight_zero_pct": round(100.0 * (tot_w - tot_nz) / tot_w, 4),
        "zero_breakdown": {
            "explicit_written_zero": tot_exp0,
            "explicit_written_zero_pct_of_weights": round(100.0 * tot_exp0 / tot_w, 4),
            "structural_zero_nonpawn_rows": tot_nonpawn0,
            "structural_zero_nonpawn_rows_pct_of_weights": round(100.0 * tot_nonpawn0 / tot_w, 4),
            "structural_zero_sparse_connectivity": tot_sparse0,
            "structural_zero_sparse_connectivity_pct_of_weights": round(100.0 * tot_sparse0 / tot_w, 4),
            "unallocated_padding_zero": tot_pad0,
            "unallocated_padding_zero_pct_of_weights": round(100.0 * tot_pad0 / tot_w, 4),
        },
        "index_tensors_count": 8,
        "index_entries_total": total_actual - tot_w,
        "multi_write_cells": multi_summary,
        "map_csv_rows": len(map_rows),
        "concepts_csv_rows": len(concept_rows),
        "top_level_blocks": {
            k: {
                "units": v["units"],
                "weights": v["weights"],
                "nonzero": v["nonzero"],
                "index_entries": v["index_entries"],
                "explicit_zero": v["explicit_zero"],
                "sparse_zero": v["sparse_zero"],
                "padding_zero": v["padding_zero"],
                "tensors": sorted(v["tensors"]),
                "lines": fmt_lines(v["lines"]),
            }
            for k, v in sorted(block_summary.items())
        },
    }
    (HERE / "neon_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def main():
    tensors, saved_path = run_traced_generator()
    sha_res = verify_sha256(Path(saved_path))
    summary = build_maps(tensors)
    print("\n=== NEON TRACEMAP SUMMARY ===")
    print(f"41/41 tensors bit-identical: {sha_res['all_tensors_identical']}")
    print(f".npz file sha256 identical:  {sha_res['file_sha256_identical']} ({sha_res['file_sha256_traced']})")
    print(f"Total values (41 tensors):   {summary['total_values_all_41_tensors']:,}")
    print(f"Weight values (33 tensors):  {summary['weight_values_total']:,}  (nonzero: {summary['weight_values_nonzero']:,}, zero: {summary['weight_values_zero_total']:,} = {summary['weight_zero_pct']}%)")
    print(f"Index entries (8 tensors):   {summary['index_entries_total']:,}")
    zb = summary["zero_breakdown"]
    print("Zero breakdown (weight tensors):")
    print(f"  Explicit written zero:              {zb['explicit_written_zero']:>10,} ({zb['explicit_written_zero_pct_of_weights']:.3f}%)")
    print(f"  Structural zero (non-pawn rows):    {zb['structural_zero_nonpawn_rows']:>10,} ({zb['structural_zero_nonpawn_rows_pct_of_weights']:.3f}%)")
    print(f"  Structural zero (sparse conn):      {zb['structural_zero_sparse_connectivity']:>10,} ({zb['structural_zero_sparse_connectivity_pct_of_weights']:.3f}%)")
    print(f"  Unallocated / padded zero slots:    {zb['unallocated_padding_zero']:>10,} ({zb['unallocated_padding_zero_pct_of_weights']:.3f}%)")
    print(f"Multi-write cells:           {summary['multi_write_cells']}")
    print(f"map.csv rows:                {summary['map_csv_rows']:,}")
    print(f"concepts.csv rows:           {summary['concepts_csv_rows']:,}")


if __name__ == "__main__":
    main()
