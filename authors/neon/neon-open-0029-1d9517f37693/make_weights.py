#!/usr/bin/env python3
"""
PureNetV21 (RayNet v2) — Hand-Authored 4-Layer Pure Neural Network for Chess.
Zero training, zero fitting, zero automated tuning. Every weight is hand-set
deterministically from chess knowledge.

Architecture (100% pure neural network over raw 768 piece-square + 6 FEN inputs):
  - Layer 1A (Linear Skip):     W_lin[768, 20] -> MG/EG material+PSQT, phase, counts, OCB, npm
  - Layer 1B (Ray-Clear):       W1_ray[768, 518] + ClippedReLU[0,1] -> exact unobstructed rays
  - Layer 1C (Pawn-Only):       W1_psq[768, 16*64] (spatial [0,1]) + W1_pstruct[768, 512] ([0,64])
  - Layer 1D (HalfKAv2_hm):     W1_k[32, 768, 48] + ClippedReLU[0,64] -> shelter, storm, EG king/passer
  - Layer 2  (Bilinear Ray):    Sparse bilinear contraction of (x, [1, h1_ray]) -> 18 exact 64-sq attack/
                                check-ray/king-ring planes + exact 2-hit planes + 3-segment ClippedReLU
                                concave per-piece mobility MLP (WN, WB, WR, WQ, BN, BB, BR, BQ)
  - Layer 3  (Spatial 1x1 Conv):Two-stage 1x1 Conv (ClippedReLU[0,1]) over 64 squares + Global Sum Pool
                                -> 80 channels (40 symmetric W/B pairs: exact threats, hanging pieces,
                                king-ring attackers, weak king squares, safe N/B/R/Q & contact checks,
                                outposts, rook open/7th/battery, passed-pawn stop control, space)
  - Layer 4  (Uniform GLU):     64-unit GLU + linear skip -> tapered MG/EG output * scale gate [0,1]
                                (quadratic king safety, material imbalances, OCB/low-pawn/50-move scaling,
                                insufficient material, outside passer, space*pieces, opposite-castle storm,
                                winning mop-up)
"""

import math
import os
import numpy as np

# =============================================================================
# Architecture Dimensions
# =============================================================================
IN_DIM = 768
FEN_DIM = 6
LIN_DIM = 24
QA_LIN = 64

N_RAY = 518
C_PSQ = 16
H_PSTRUCT = 512
PSTRUCT_OUT = 10
QA_PAWN = 64

NUM_KB = 32
H_K = 48
QA_K = 64

C_L2_PLANES = 18
C_Z_BASE = 12 + C_PSQ + C_L2_PLANES + 4 + 5  # 55 base spatial planes
C_Z_DERIVED = 22                             # 22 Stage-3A derived planes -> total 77
C_Z_TOTAL = C_Z_BASE + C_Z_DERIVED           # 77
C3_OUT = 92                                  # 46 symmetric W/B pairs

U_DIM = 162
H4_DIM = 96

# Piece indices
WP, WN, WB, WR, WQ, WK = 0, 1, 2, 3, 4, 5
BP, BN, BB, BR, BQ, BK = 6, 7, 8, 9, 10, 11

# =============================================================================
# Geometry Helpers (used ONLY at weight construction time in Python!)
# =============================================================================
def table_from_ranks(rank8_to_rank1):
    """Convert 8 strings/lists ordered rank8..rank1 into a1=0..h8=63 array."""
    assert len(rank8_to_rank1) == 8
    out = [0] * 64
    for i, row in enumerate(rank8_to_rank1):
        r = 7 - i
        assert len(row) == 8
        for f in range(8):
            out[r * 8 + f] = row[f]
    return out


def flip_sq(sq):
    return sq ^ 56


def sq_rf(r, f):
    return r * 8 + f


def feat(p, sq):
    return p * 64 + sq


def cheb_dist(s1, s2):
    return max(abs((s1 >> 3) - (s2 >> 3)), abs((s1 & 7) - (s2 & 7)))


def manh_dist(s1, s2):
    return abs((s1 >> 3) - (s2 >> 3)) + abs((s1 & 7) - (s2 & 7))


def is_light_sq(sq):
    return ((sq >> 3) + (sq & 7)) & 1


def knight_targets(sq):
    r, f = sq >> 3, sq & 7
    res = []
    for dr, df in ((-2, -1), (-2, 1), (-1, -2), (-1, 2), (1, -2), (1, 2), (2, -1), (2, 1)):
        nr, nf = r + dr, f + df
        if 0 <= nr < 8 and 0 <= nf < 8:
            res.append(nr * 8 + nf)
    return res


def king_targets(sq):
    r, f = sq >> 3, sq & 7
    res = []
    for dr in (-1, 0, 1):
        for df in (-1, 0, 1):
            if dr == 0 and df == 0:
                continue
            nr, nf = r + dr, f + df
            if 0 <= nr < 8 and 0 <= nf < 8:
                res.append(nr * 8 + nf)
    return res


def king_ring_squares(ksq, color):
    """Extended king ring: 3x3 around king (clamped) + 1 rank forward (ranks 1..3 for rank-1 king, never rank 4!)."""
    kr, kf = ksq >> 3, ksq & 7
    cr = max(1, min(6, kr))
    cf = max(1, min(6, kf))
    s = set()
    for dr in (-1, 0, 1):
        for df in (-1, 0, 1):
            s.add((cr + dr) * 8 + (cf + df))
    fwd = 1 if color == 0 else -1
    fr = kr + 2 * fwd
    if 0 <= fr < 8:
        for df in (-1, 0, 1):
            s.add(fr * 8 + (cf + df))
    return sorted(s)


def ray_between(s1, s2):
    """Return list of squares strictly between s1 and s2 if aligned orth/diag, else None."""
    r1, f1 = s1 >> 3, s1 & 7
    r2, f2 = s2 >> 3, s2 & 7
    dr, df = r2 - r1, f2 - f1
    if dr == 0 and df == 0:
        return None
    if dr != 0 and df != 0 and abs(dr) != abs(df):
        return None
    sr = 0 if dr == 0 else (1 if dr > 0 else -1)
    sf = 0 if df == 0 else (1 if df > 0 else -1)
    res = []
    r, f = r1 + sr, f1 + sf
    while r != r2 or f != f2:
        res.append(r * 8 + f)
        r += sr
        f += sf
    return res


# =============================================================================
# Layer 1A: Material + PSQT + Linear Skip (W_lin[768, 20])
# =============================================================================
def build_psqt():
    MAT_MG = [95, 325, 342, 505, 995, 0]
    MAT_EG = [112, 315, 338, 550, 1030, 0]

    PAWN_MG = table_from_ranks([
        [  0,   0,   0,   0,   0,   0,   0,   0],
        [ 52,  56,  54,  58,  58,  54,  56,  52],
        [ 14,  18,  24,  30,  30,  24,  18,  14],
        [  2,   8,  14,  24,  24,  14,   8,   2],
        [ -4,   2,  10,  22,  22,  10,   2,  -4],
        [ -6,  -2,   4,  10,  10,   4,  -2,  -6],
        [ -2,   6,   4, -12, -12,   4,   6,  -2],
        [  0,   0,   0,   0,   0,   0,   0,   0],
    ])
    PAWN_EG = table_from_ranks([
        [  0,   0,   0,   0,   0,   0,   0,   0],
        [ 86,  84,  82,  80,  80,  82,  84,  86],
        [ 48,  46,  42,  38,  38,  42,  46,  48],
        [ 22,  20,  16,  12,  12,  16,  20,  22],
        [  8,   6,   4,   2,   2,   4,   6,   8],
        [  0,  -2,  -4,  -4,  -4,  -4,  -2,   0],
        [ -2,  -4,  -6,  -6,  -6,  -6,  -4,  -2],
        [  0,   0,   0,   0,   0,   0,   0,   0],
    ])

    KNIGHT_MG = table_from_ranks([
        [-42, -26, -18, -14, -14, -18, -26, -42],
        [-24,  -8,   4,  10,  10,   4,  -8, -24],
        [-14,   6,  18,  24,  24,  18,   6, -14],
        [-10,   8,  20,  26,  26,  20,   8, -10],
        [-10,   6,  16,  22,  22,  16,   6, -10],
        [-16,   0,  10,  12,  12,  10,   0, -16],
        [-26, -12,  -2,   2,   2,  -2, -12, -26],
        [-40, -22, -16, -12, -12, -16, -22, -40],
    ])
    KNIGHT_EG = table_from_ranks([
        [-34, -20, -12,  -8,  -8, -12, -20, -34],
        [-20,  -8,   2,   6,   6,   2,  -8, -20],
        [-10,   4,  12,  16,  16,  12,   4, -10],
        [ -8,   4,  16,  20,  20,  16,   4,  -8],
        [ -8,   4,  16,  18,  18,  16,   4,  -8],
        [-12,   0,   8,  12,  12,   8,   0, -12],
        [-22, -10,  -2,   2,   2,  -2, -10, -22],
        [-36, -22, -14, -10, -10, -14, -22, -36],
    ])

    BISHOP_MG = table_from_ranks([
        [-18, -10, -10,  -8,  -8, -10, -10, -18],
        [ -8,   4,   0,   2,   2,   0,   4,  -8],
        [ -6,   6,  10,  12,  12,  10,   6,  -6],
        [ -4,   8,  12,  16,  16,  12,   8,  -4],
        [ -4,   8,  12,  16,  16,  12,   8,  -4],
        [ -6,  10,  10,  10,  10,  10,  10,  -6],
        [ -6,  12,   6,   4,   4,   6,  12,  -6],
        [-16,  -8, -10, -10, -10, -10,  -8, -16],
    ])
    BISHOP_EG = table_from_ranks([
        [-12,  -6,  -4,  -4,  -4,  -4,  -6, -12],
        [ -6,   0,   2,   4,   4,   2,   0,  -6],
        [ -4,   4,   8,  10,  10,   8,   4,  -4],
        [ -2,   6,  10,  12,  12,  10,   6,  -2],
        [ -2,   6,  10,  12,  12,  10,   6,  -2],
        [ -4,   4,   8,  10,  10,   8,   4,  -4],
        [ -6,   0,   2,   4,   4,   2,   0,  -6],
        [-12,  -6,  -4,  -4,  -4,  -4,  -6, -12],
    ])

    ROOK_MG = table_from_ranks([
        [  4,   6,   8,  10,  10,   8,   6,   4],
        [ 10,  12,  14,  16,  16,  14,  12,  10],
        [ -2,   2,   4,   6,   6,   4,   2,  -2],
        [ -4,  -2,   2,   4,   4,   2,  -2,  -4],
        [ -6,  -2,   0,   4,   4,   0,  -2,  -6],
        [ -6,  -2,   0,   4,   4,   0,  -2,  -6],
        [ -6,  -2,   0,   4,   4,   0,  -2,  -6],
        [ -4,   0,   4,  10,  10,   4,   0,  -4],
    ])
    ROOK_EG = table_from_ranks([
        [  6,   8,  10,  10,  10,  10,   8,   6],
        [  8,  10,  12,  12,  12,  12,  10,   8],
        [  2,   4,   4,   4,   4,   4,   4,   2],
        [  0,   2,   2,   2,   2,   2,   2,   0],
        [ -2,   0,   0,   0,   0,   0,   0,  -2],
        [ -4,  -2,  -2,  -2,  -2,  -2,  -2,  -4],
        [ -6,  -4,  -4,  -4,  -4,  -4,  -4,  -6],
        [ -8,  -6,  -4,  -4,  -4,  -4,  -6,  -8],
    ])

    QUEEN_MG = table_from_ranks([
        [-14,  -8,  -6,  -4,  -4,  -6,  -8, -14],
        [ -6,   0,   4,   4,   4,   4,   0,  -6],
        [ -4,   2,   6,   6,   6,   6,   2,  -4],
        [ -4,   2,   6,   8,   8,   6,   2,  -4],
        [ -4,   2,   6,   8,   8,   6,   2,  -4],
        [ -6,   4,   6,   6,   6,   6,   4,  -6],
        [ -8,   2,   6,   6,   6,   6,   2,  -8],
        [-12,  -6,  -4,   2,   2,  -4,  -6, -12],
    ])
    QUEEN_EG = table_from_ranks([
        [-18, -10,  -6,  -4,  -4,  -6, -10, -18],
        [-10,  -2,   4,   6,   6,   4,  -2, -10],
        [ -6,   4,   8,  12,  12,   8,   4,  -6],
        [ -4,   6,  12,  16,  16,  12,   6,  -4],
        [ -4,   6,  12,  16,  16,  12,   6,  -4],
        [ -6,   4,   8,  12,  12,   8,   4,  -6],
        [-12,  -4,   2,   4,   4,   2,  -4, -12],
        [-20, -12,  -8,  -6,  -6,  -8, -12, -20],
    ])

    KING_MG = table_from_ranks([
        [-48, -56, -56, -66, -66, -56, -56, -48],
        [-42, -52, -52, -62, -62, -52, -52, -42],
        [-34, -44, -44, -52, -52, -44, -44, -34],
        [-24, -34, -34, -42, -42, -34, -34, -24],
        [-16, -26, -26, -34, -34, -26, -26, -16],
        [-10, -18, -22, -26, -26, -22, -18, -10],
        [  2,   2,  -6, -14, -14,  -6,   2,   2],
        [ 16,  30,  14, -10,  -6,   4,  32,  18],
    ])
    KING_EG = table_from_ranks([
        [-36, -20, -10,  -6,  -6, -10, -20, -36],
        [-18,  -2,   8,  14,  14,   8,  -2, -18],
        [-10,   8,  18,  24,  24,  18,   8, -10],
        [ -6,  12,  24,  32,  32,  24,  12,  -6],
        [ -6,  12,  24,  32,  32,  24,  12,  -6],
        [-10,   6,  16,  22,  22,  16,   6, -10],
        [-20,  -6,   4,  10,  10,   4,  -6, -20],
        [-38, -22, -12,  -8,  -8, -12, -22, -38],
    ])

    psqt_mg = [PAWN_MG, KNIGHT_MG, BISHOP_MG, ROOK_MG, QUEEN_MG, KING_MG]
    psqt_eg = [PAWN_EG, KNIGHT_EG, BISHOP_EG, ROOK_EG, QUEEN_EG, KING_EG]
    return MAT_MG, MAT_EG, psqt_mg, psqt_eg


def build_w_lin():
    MAT_MG, MAT_EG, psqt_mg, psqt_eg = build_psqt()
    W_lin = np.zeros((IN_DIM, LIN_DIM), dtype=np.int32)
    b_lin = np.zeros((LIN_DIM,), dtype=np.int32)
    PHASE_W = [0, 1, 1, 2, 4, 0]
    NPM_W = [0, 3, 3, 5, 9, 0]

    for pt in range(6):
        for sq in range(64):
            w_mg = MAT_MG[pt] + psqt_mg[pt][sq]
            w_eg = MAT_EG[pt] + psqt_eg[pt][sq]
            # White
            fw = feat(pt, sq)
            W_lin[fw, 0] = w_mg * QA_LIN
            W_lin[fw, 1] = w_eg * QA_LIN
            W_lin[fw, 2] = PHASE_W[pt] * QA_LIN
            if pt < 5:
                W_lin[fw, 3 + pt] = QA_LIN
            if pt == WB:
                W_lin[fw, 13 if is_light_sq(sq) else 14] = QA_LIN
            if NPM_W[pt]:
                W_lin[fw, 17] = NPM_W[pt] * QA_LIN
            if pt == WP:
                r_w, f_w = sq >> 3, sq & 7
                cw = 2 if (2 <= f_w <= 5) else 1
                W_lin[fw, 19 if is_light_sq(sq) else 20] = cw * QA_LIN
                if 2 <= r_w <= 5 and 2 <= f_w <= 5:
                    W_lin[fw, 23] = QA_LIN

            # Black (exact vertical mirror)
            bsq = flip_sq(sq)
            fb = feat(pt + 6, bsq)
            W_lin[fb, 0] = -w_mg * QA_LIN
            W_lin[fb, 1] = -w_eg * QA_LIN
            W_lin[fb, 2] = PHASE_W[pt] * QA_LIN
            if pt < 5:
                W_lin[fb, 8 + pt] = QA_LIN
            if pt == WB:
                W_lin[fb, 15 if is_light_sq(bsq) else 16] = QA_LIN
            if NPM_W[pt]:
                W_lin[fb, 18] = NPM_W[pt] * QA_LIN
            if pt == WP:
                r_b, f_b = bsq >> 3, bsq & 7
                cw = 2 if (2 <= f_b <= 5) else 1
                W_lin[fb, 21 if is_light_sq(bsq) else 22] = cw * QA_LIN
                if 2 <= r_b <= 5 and 2 <= f_b <= 5:
                    W_lin[fb, 23] = QA_LIN

    return W_lin, b_lin


# =============================================================================
# Layer 1B: Exact Ray-Clear Neurons (W1_ray[768, 518])
# =============================================================================
def build_w1_ray():
    ray_pairs = []
    pair_to_idx = {}
    for s1 in range(64):
        for s2 in range(s1 + 1, 64):
            btw = ray_between(s1, s2)
            if btw is not None and len(btw) >= 1:
                idx = len(ray_pairs)
                ray_pairs.append((s1, s2, btw))
                pair_to_idx[(s1, s2)] = idx
                pair_to_idx[(s2, s1)] = idx
    assert len(ray_pairs) == N_RAY, f"Expected {N_RAY} rays, got {len(ray_pairs)}"

    W1_ray = np.zeros((IN_DIM, N_RAY), dtype=np.int8)
    b1_ray = np.ones((N_RAY,), dtype=np.int8)
    for idx, (s1, s2, btw) in enumerate(ray_pairs):
        for q in btw:
            for p in range(12):
                W1_ray[feat(p, q), idx] = -1
    return W1_ray, b1_ray, pair_to_idx


# =============================================================================
# Layer 1C: Pawn-Only Spatial Planes (16x64) + Pawn Structure (512 neurons)
# =============================================================================
def build_w1_pawn():
    # --- 1C-spatial: W1_psq[768, 16*64] (int8), b1_psq[16*64] (int8), ClippedReLU[0,1] ---
    W1_psq = np.zeros((IN_DIM, C_PSQ * 64), dtype=np.int8)
    b1_psq = np.zeros((C_PSQ * 64,), dtype=np.int8)

    def pidx(ch, sq):
        return ch * 64 + sq

    # 0, 1: att_WP, att_BP; 2, 3: att2_WP, att2_BP
    for sq in range(64):
        r, f = sq >> 3, sq & 7
        # White pawn attacks on sq come from (r-1, f-1) and (r-1, f+1)
        if r >= 2:  # white pawns only exist on ranks 1..6 (0-indexed)
            if f > 0:
                W1_psq[feat(WP, (r - 1) * 8 + (f - 1)), pidx(0, sq)] = 1
                W1_psq[feat(WP, (r - 1) * 8 + (f - 1)), pidx(2, sq)] = 1
            if f < 7:
                W1_psq[feat(WP, (r - 1) * 8 + (f + 1)), pidx(0, sq)] = 1
                W1_psq[feat(WP, (r - 1) * 8 + (f + 1)), pidx(2, sq)] = 1
        b1_psq[pidx(2, sq)] = -1

        # Black pawn attacks on sq come from (r+1, f-1) and (r+1, f+1)
        if r <= 5:
            if f > 0:
                W1_psq[feat(BP, (r + 1) * 8 + (f - 1)), pidx(1, sq)] = 1
                W1_psq[feat(BP, (r + 1) * 8 + (f - 1)), pidx(3, sq)] = 1
            if f < 7:
                W1_psq[feat(BP, (r + 1) * 8 + (f + 1)), pidx(1, sq)] = 1
                W1_psq[feat(BP, (r + 1) * 8 + (f + 1)), pidx(3, sq)] = 1
        b1_psq[pidx(3, sq)] = -1

    # 4, 5: passer_W, passer_B
    # 6, 7: passer_stop_W (ranks 4..7 -> r=3..6, placed on sq+8), passer_stop_B
    # 14, 15: adv_passer_stop_W (ranks 6..7 -> r=5..6, placed on sq+8), adv_passer_stop_B
    for r in range(1, 7):
        for f in range(8):
            sq = sq_rf(r, f)
            # White passer on sq
            W1_psq[feat(WP, sq), pidx(4, sq)] = 1
            for rr in range(r + 1, 7):
                W1_psq[feat(WP, sq_rf(rr, f)), pidx(4, sq)] = -1
                for df in (-1, 0, 1):
                    nf = f + df
                    if 0 <= nf < 8:
                        W1_psq[feat(BP, sq_rf(rr, nf)), pidx(4, sq)] = -1
            if r >= 3:
                stop = sq + 8
                W1_psq[feat(WP, sq), pidx(6, stop)] = 1
                for rr in range(r + 1, 7):
                    W1_psq[feat(WP, sq_rf(rr, f)), pidx(6, stop)] = -1
                    for df in (-1, 0, 1):
                        nf = f + df
                        if 0 <= nf < 8:
                            W1_psq[feat(BP, sq_rf(rr, nf)), pidx(6, stop)] = -1
                if r >= 5:
                    W1_psq[feat(WP, sq), pidx(14, stop)] = 1
                    for rr in range(r + 1, 7):
                        W1_psq[feat(WP, sq_rf(rr, f)), pidx(14, stop)] = -1
                        for df in (-1, 0, 1):
                            nf = f + df
                            if 0 <= nf < 8:
                                W1_psq[feat(BP, sq_rf(rr, nf)), pidx(14, stop)] = -1

            # Black mirror
            bsq = flip_sq(sq)
            br = bsq >> 3
            W1_psq[feat(BP, bsq), pidx(5, bsq)] = 1
            for rr in range(1, br):
                W1_psq[feat(BP, sq_rf(rr, f)), pidx(5, bsq)] = -1
                for df in (-1, 0, 1):
                    nf = f + df
                    if 0 <= nf < 8:
                        W1_psq[feat(WP, sq_rf(rr, nf)), pidx(5, bsq)] = -1
            if r >= 3:
                bstop = bsq - 8
                W1_psq[feat(BP, bsq), pidx(7, bstop)] = 1
                for rr in range(1, br):
                    W1_psq[feat(BP, sq_rf(rr, f)), pidx(7, bstop)] = -1
                    for df in (-1, 0, 1):
                        nf = f + df
                        if 0 <= nf < 8:
                            W1_psq[feat(WP, sq_rf(rr, nf)), pidx(7, bstop)] = -1
                if r >= 5:
                    W1_psq[feat(BP, bsq), pidx(15, bstop)] = 1
                    for rr in range(1, br):
                        W1_psq[feat(BP, sq_rf(rr, f)), pidx(15, bstop)] = -1
                        for df in (-1, 0, 1):
                            nf = f + df
                            if 0 <= nf < 8:
                                W1_psq[feat(WP, sq_rf(rr, nf)), pidx(15, bstop)] = -1

    # 8, 9: outpost_W (ranks 4..6 -> r=3..5, files b..g), outpost_B (mirror)
    for r in range(3, 6):
        for f in range(1, 7):
            sq = sq_rf(r, f)
            W1_psq[feat(WP, sq_rf(r - 1, f - 1)), pidx(8, sq)] = 1
            W1_psq[feat(WP, sq_rf(r - 1, f + 1)), pidx(8, sq)] = 1
            for rr in range(r + 1, 7):
                W1_psq[feat(BP, sq_rf(rr, f - 1)), pidx(8, sq)] = -2
                W1_psq[feat(BP, sq_rf(rr, f + 1)), pidx(8, sq)] = -2

            bsq = flip_sq(sq)
            br = bsq >> 3
            W1_psq[feat(BP, sq_rf(br + 1, f - 1)), pidx(9, bsq)] = 1
            W1_psq[feat(BP, sq_rf(br + 1, f + 1)), pidx(9, bsq)] = 1
            for rr in range(1, br):
                W1_psq[feat(WP, sq_rf(rr, f - 1)), pidx(9, bsq)] = -2
                W1_psq[feat(WP, sq_rf(rr, f + 1)), pidx(9, bsq)] = -2

    # 10, 11: no_WP_file, no_BP_file
    for f in range(8):
        for r in range(8):
            sq = sq_rf(r, f)
            b1_psq[pidx(10, sq)] = 1
            b1_psq[pidx(11, sq)] = 1
            for pr in range(1, 7):
                W1_psq[feat(WP, sq_rf(pr, f)), pidx(10, sq)] = -1
                W1_psq[feat(BP, sq_rf(pr, f)), pidx(11, sq)] = -1

    # 12, 13: low_WP (rank 2..3 OR blocked by pawn ahead), low_BP
    for r in range(1, 7):
        for f in range(8):
            sq = sq_rf(r, f)
            if r <= 2:
                W1_psq[feat(WP, sq), pidx(12, sq)] = 1
            else:
                b1_psq[pidx(12, sq)] = -1
                W1_psq[feat(WP, sq), pidx(12, sq)] = 1
                if r < 6:
                    W1_psq[feat(WP, sq + 8), pidx(12, sq)] = 1
                    W1_psq[feat(BP, sq + 8), pidx(12, sq)] = 1

            bsq = flip_sq(sq)
            br = bsq >> 3
            if r <= 2:
                W1_psq[feat(BP, bsq), pidx(13, bsq)] = 1
            else:
                b1_psq[pidx(13, bsq)] = -1
                W1_psq[feat(BP, bsq), pidx(13, bsq)] = 1
                if br > 1:
                    W1_psq[feat(BP, bsq - 8), pidx(13, bsq)] = 1
                    W1_psq[feat(WP, bsq - 8), pidx(13, bsq)] = 1

    # --- 1C-struct: W1_pstruct[768, 512] (int16), b1_pstruct[512] (int16), W_pstruct_out[512, 10] (int16) ---
    W1_pstruct = np.zeros((IN_DIM, H_PSTRUCT), dtype=np.int16)
    b1_pstruct = np.zeros((H_PSTRUCT,), dtype=np.int16)
    W_pstruct_out = np.zeros((H_PSTRUCT, PSTRUCT_OUT), dtype=np.int16)

    cur = 0

    def alloc_ps(mg, eg, extra=None):
        nonlocal cur
        idx = cur
        cur += 1
        assert cur <= H_PSTRUCT, f"H_PSTRUCT overflow: {cur}"
        W_pstruct_out[idx, 0] = mg
        W_pstruct_out[idx, 1] = eg
        if extra:
            for col, val in extra:
                W_pstruct_out[idx, col] = val
        return idx

    # 1. Passed Pawns (48 x 2 = 96)
    PASS_MG = [0, 4, 7, 12, 26, 52, 92, 0]
    PASS_EG = [0, 10, 16, 28, 54, 96, 160, 0]
    EDGE_BONUS = [8, 3, 0, 0, 0, 0, 3, 8]
    for r in range(1, 7):
        for f in range(8):
            sq = sq_rf(r, f)
            eg_v = PASS_EG[r] + (EDGE_BONUS[f] if r >= 3 else 0)
            iw = alloc_ps(PASS_MG[r], eg_v)
            W1_pstruct[feat(WP, sq), iw] = QA_PAWN
            for rr in range(r + 1, 7):
                W1_pstruct[feat(WP, sq_rf(rr, f)), iw] = -QA_PAWN
                for df in (-1, 0, 1):
                    nf = f + df
                    if 0 <= nf < 8:
                        W1_pstruct[feat(BP, sq_rf(rr, nf)), iw] = -QA_PAWN

            bsq = flip_sq(sq)
            br = bsq >> 3
            ib = alloc_ps(-PASS_MG[r], -eg_v)
            W1_pstruct[feat(BP, bsq), ib] = QA_PAWN
            for rr in range(1, br):
                W1_pstruct[feat(BP, sq_rf(rr, f)), ib] = -QA_PAWN
                for df in (-1, 0, 1):
                    nf = f + df
                    if 0 <= nf < 8:
                        W1_pstruct[feat(WP, sq_rf(rr, nf)), ib] = -QA_PAWN

    # 2. Protected Passed Pawns (ranks 4..7: 32 x 2 = 64)
    PPASS_MG = [0, 0, 0, 6, 12, 20, 30, 0]
    PPASS_EG = [0, 0, 0, 8, 16, 28, 42, 0]
    for r in range(3, 7):
        for f in range(8):
            sq = sq_rf(r, f)
            iw = alloc_ps(PPASS_MG[r], PPASS_EG[r])
            b1_pstruct[iw] = -QA_PAWN
            W1_pstruct[feat(WP, sq), iw] = QA_PAWN
            if f > 0:
                W1_pstruct[feat(WP, sq_rf(r - 1, f - 1)), iw] = QA_PAWN
            if f < 7:
                W1_pstruct[feat(WP, sq_rf(r - 1, f + 1)), iw] = QA_PAWN
            for rr in range(r + 1, 7):
                for df in (-1, 0, 1):
                    nf = f + df
                    if 0 <= nf < 8:
                        W1_pstruct[feat(BP, sq_rf(rr, nf)), iw] = -2 * QA_PAWN

            bsq = flip_sq(sq)
            br = bsq >> 3
            ib = alloc_ps(-PPASS_MG[r], -PPASS_EG[r])
            b1_pstruct[ib] = -QA_PAWN
            W1_pstruct[feat(BP, bsq), ib] = QA_PAWN
            if f > 0:
                W1_pstruct[feat(BP, sq_rf(br + 1, f - 1)), ib] = QA_PAWN
            if f < 7:
                W1_pstruct[feat(BP, sq_rf(br + 1, f + 1)), ib] = QA_PAWN
            for rr in range(1, br):
                for df in (-1, 0, 1):
                    nf = f + df
                    if 0 <= nf < 8:
                        W1_pstruct[feat(WP, sq_rf(rr, nf)), ib] = -2 * QA_PAWN

    # 3. Connected (Pawn-Defended) Pawns (ranks 3..7: 40 x 2 = 80)
    CONN_MG = [0, 0, 6, 9, 13, 18, 22, 0]
    CONN_EG = [0, 0, 4, 8, 13, 20, 28, 0]
    for r in range(2, 7):
        for f in range(8):
            sq = sq_rf(r, f)
            iw = alloc_ps(CONN_MG[r], CONN_EG[r])
            b1_pstruct[iw] = -QA_PAWN
            W1_pstruct[feat(WP, sq), iw] = QA_PAWN
            if f > 0:
                W1_pstruct[feat(WP, sq_rf(r - 1, f - 1)), iw] = QA_PAWN
            if f < 7:
                W1_pstruct[feat(WP, sq_rf(r - 1, f + 1)), iw] = QA_PAWN

            bsq = flip_sq(sq)
            br = bsq >> 3
            ib = alloc_ps(-CONN_MG[r], -CONN_EG[r])
            b1_pstruct[ib] = -QA_PAWN
            W1_pstruct[feat(BP, bsq), ib] = QA_PAWN
            if f > 0:
                W1_pstruct[feat(BP, sq_rf(br + 1, f - 1)), ib] = QA_PAWN
            if f < 7:
                W1_pstruct[feat(BP, sq_rf(br + 1, f + 1)), ib] = QA_PAWN

    # 4. Pawn Phalanx (horizontal pairs, ranks 3..6: 28 x 2 = 56)
    PHAL_MG = [0, 0, 5, 10, 14, 18, 0, 0]
    PHAL_EG = [0, 0, 3, 6, 12, 18, 0, 0]
    for r in range(2, 6):
        for f in range(7):
            sq1, sq2 = sq_rf(r, f), sq_rf(r, f + 1)
            iw = alloc_ps(PHAL_MG[r], PHAL_EG[r])
            b1_pstruct[iw] = -QA_PAWN
            W1_pstruct[feat(WP, sq1), iw] = QA_PAWN
            W1_pstruct[feat(WP, sq2), iw] = QA_PAWN

            bsq1, bsq2 = flip_sq(sq1), flip_sq(sq2)
            ib = alloc_ps(-PHAL_MG[r], -PHAL_EG[r])
            b1_pstruct[ib] = -QA_PAWN
            W1_pstruct[feat(BP, bsq1), ib] = QA_PAWN
            W1_pstruct[feat(BP, bsq2), ib] = QA_PAWN

    # 5. Connected Passed Pawns (horizontal pairs, ranks 4..7: 28 x 2 = 56)
    CPASS_MG = [0, 0, 0, 12, 24, 46, 72, 0]
    CPASS_EG = [0, 0, 0, 18, 36, 68, 110, 0]
    for r in range(3, 7):
        for f in range(7):
            sq1, sq2 = sq_rf(r, f), sq_rf(r, f + 1)
            iw = alloc_ps(CPASS_MG[r], CPASS_EG[r])
            b1_pstruct[iw] = -QA_PAWN
            W1_pstruct[feat(WP, sq1), iw] = QA_PAWN
            W1_pstruct[feat(WP, sq2), iw] = QA_PAWN
            for rr in range(r + 1, 7):
                for nf in range(max(0, f - 1), min(8, f + 3)):
                    W1_pstruct[feat(BP, sq_rf(rr, nf)), iw] = -2 * QA_PAWN

            bsq1, bsq2 = flip_sq(sq1), flip_sq(sq2)
            br = bsq1 >> 3
            ib = alloc_ps(-CPASS_MG[r], -CPASS_EG[r])
            b1_pstruct[ib] = -QA_PAWN
            W1_pstruct[feat(BP, bsq1), ib] = QA_PAWN
            W1_pstruct[feat(BP, bsq2), ib] = QA_PAWN
            for rr in range(1, br):
                for nf in range(max(0, f - 1), min(8, f + 3)):
                    W1_pstruct[feat(WP, sq_rf(rr, nf)), ib] = -2 * QA_PAWN

    # 6. Backward Pawns (ranks 2..5: 32 x 2 = 64)
    for r in range(1, 5):
        for f in range(8):
            sq = sq_rf(r, f)
            iw = alloc_ps(-11, -14)
            b1_pstruct[iw] = -QA_PAWN
            W1_pstruct[feat(WP, sq), iw] = QA_PAWN
            # Stop square sq+8 attacked by enemy pawn from (r+2, f+-1)
            if r + 2 <= 6:
                if f > 0:
                    W1_pstruct[feat(BP, sq_rf(r + 2, f - 1)), iw] = QA_PAWN
                if f < 7:
                    W1_pstruct[feat(BP, sq_rf(r + 2, f + 1)), iw] = QA_PAWN
            # No own pawn behind or beside on adjacent files
            for rr in range(1, r + 1):
                if f > 0:
                    W1_pstruct[feat(WP, sq_rf(rr, f - 1)), iw] = -2 * QA_PAWN
                if f < 7:
                    W1_pstruct[feat(WP, sq_rf(rr, f + 1)), iw] = -2 * QA_PAWN

            bsq = flip_sq(sq)
            br = bsq >> 3
            ib = alloc_ps(11, 14)
            b1_pstruct[ib] = -QA_PAWN
            W1_pstruct[feat(BP, bsq), ib] = QA_PAWN
            if br - 2 >= 1:
                if f > 0:
                    W1_pstruct[feat(WP, sq_rf(br - 2, f - 1)), ib] = QA_PAWN
                if f < 7:
                    W1_pstruct[feat(WP, sq_rf(br - 2, f + 1)), ib] = QA_PAWN
            for rr in range(br, 7):
                if f > 0:
                    W1_pstruct[feat(BP, sq_rf(rr, f - 1)), ib] = -2 * QA_PAWN
                if f < 7:
                    W1_pstruct[feat(BP, sq_rf(rr, f + 1)), ib] = -2 * QA_PAWN

    # 7. Isolated, Doubled, and Doubled-Isolated Pawns (16 + 16 + 16 = 48)
    for f in range(8):
        # Isolated
        iw = alloc_ps(-13, -16)
        ib = alloc_ps(13, 16)
        for r in range(1, 7):
            W1_pstruct[feat(WP, sq_rf(r, f)), iw] = QA_PAWN
            W1_pstruct[feat(BP, sq_rf(r, f)), ib] = QA_PAWN
            for df in (-1, 1):
                nf = f + df
                if 0 <= nf < 8:
                    W1_pstruct[feat(WP, sq_rf(r, nf)), iw] = -4 * QA_PAWN
                    W1_pstruct[feat(BP, sq_rf(r, nf)), ib] = -4 * QA_PAWN
        # Doubled (>= 2 pawns on same file)
        iw = alloc_ps(-12, -20)
        ib = alloc_ps(12, 20)
        b1_pstruct[iw] = -QA_PAWN
        b1_pstruct[ib] = -QA_PAWN
        for r in range(1, 7):
            W1_pstruct[feat(WP, sq_rf(r, f)), iw] = QA_PAWN
            W1_pstruct[feat(BP, sq_rf(r, f)), ib] = QA_PAWN
        # Doubled-Isolated extra penalty
        iw = alloc_ps(-8, -12)
        ib = alloc_ps(8, 12)
        b1_pstruct[iw] = -QA_PAWN
        b1_pstruct[ib] = -QA_PAWN
        for r in range(1, 7):
            W1_pstruct[feat(WP, sq_rf(r, f)), iw] = QA_PAWN
            W1_pstruct[feat(BP, sq_rf(r, f)), ib] = QA_PAWN
            for df in (-1, 1):
                nf = f + df
                if 0 <= nf < 8:
                    W1_pstruct[feat(WP, sq_rf(r, nf)), iw] = -4 * QA_PAWN
                    W1_pstruct[feat(BP, sq_rf(r, nf)), ib] = -4 * QA_PAWN

    # 8. Candidate Passed Pawns (ranks 4..5: 16 x 2 = 32)
    for r in (3, 4):
        for f in range(8):
            sq = sq_rf(r, f)
            iw = alloc_ps(5, 10)
            b1_pstruct[iw] = -QA_PAWN
            W1_pstruct[feat(WP, sq), iw] = QA_PAWN
            # Supported by adjacent pawn on r-1 or r
            for rr in (r - 1, r):
                if f > 0:
                    W1_pstruct[feat(WP, sq_rf(rr, f - 1)), iw] = QA_PAWN
                if f < 7:
                    W1_pstruct[feat(WP, sq_rf(rr, f + 1)), iw] = QA_PAWN
            # No enemy pawn directly in front on same file, and at most 1 enemy sentinel
            for rr in range(r + 1, 7):
                W1_pstruct[feat(BP, sq_rf(rr, f)), iw] = -4 * QA_PAWN
                if f > 0:
                    W1_pstruct[feat(BP, sq_rf(rr, f - 1)), iw] = -QA_PAWN
                if f < 7:
                    W1_pstruct[feat(BP, sq_rf(rr, f + 1)), iw] = -QA_PAWN

            bsq = flip_sq(sq)
            br = bsq >> 3
            ib = alloc_ps(-5, -10)
            b1_pstruct[ib] = -QA_PAWN
            W1_pstruct[feat(BP, bsq), ib] = QA_PAWN
            for rr in (br, br + 1):
                if f > 0:
                    W1_pstruct[feat(BP, sq_rf(rr, f - 1)), ib] = QA_PAWN
                if f < 7:
                    W1_pstruct[feat(BP, sq_rf(rr, f + 1)), ib] = QA_PAWN
            for rr in range(1, br):
                W1_pstruct[feat(WP, sq_rf(rr, f)), ib] = -4 * QA_PAWN
                if f > 0:
                    W1_pstruct[feat(WP, sq_rf(rr, f - 1)), ib] = -QA_PAWN
                if f < 7:
                    W1_pstruct[feat(WP, sq_rf(rr, f + 1)), ib] = -QA_PAWN

    # 9. Classical Center Duos (4) + Wing Pawn / Wing Passer Indicators for Layer 4 (12)
    for (s1, s2), bonus in (((sq_rf(3, 3), sq_rf(3, 4)), 14), ((sq_rf(3, 2), sq_rf(3, 3)), 10)):
        iw = alloc_ps(bonus, 4)
        b1_pstruct[iw] = -QA_PAWN
        W1_pstruct[feat(WP, s1), iw] = QA_PAWN
        W1_pstruct[feat(WP, s2), iw] = QA_PAWN
        ib = alloc_ps(-bonus, -4)
        b1_pstruct[ib] = -QA_PAWN
        W1_pstruct[feat(BP, flip_sq(s1)), ib] = QA_PAWN
        W1_pstruct[feat(BP, flip_sq(s2)), ib] = QA_PAWN

    # Wing pawn counts (scaled / 4 -> [0, 1]): cols 2..5
    # 2: W qs (a-c), 3: W ks (f-h), 4: B qs (a-c), 5: B ks (f-h)
    for col, piece, files in (
        (2, WP, (0, 1, 2)), (3, WP, (5, 6, 7)),
        (4, BP, (0, 1, 2)), (5, BP, (5, 6, 7)),
    ):
        idx = alloc_ps(0, 0, extra=[(col, QA_PAWN)])
        for f in files:
            for r in range(1, 7):
                W1_pstruct[feat(piece, sq_rf(r, f)), idx] = QA_PAWN // 4

    # Wing passed pawn indicators (ranks 3..7 on a-b or g-h): cols 6..9
    # 6: W qs passer (a-b), 7: W ks passer (g-h), 8: B qs passer, 9: B ks passer
    for col, is_w, files in (
        (6, True, (0, 1)), (7, True, (6, 7)),
        (8, False, (0, 1)), (9, False, (6, 7)),
    ):
        # 2 neurons per wing (one per file)
        for f in files:
            idx = alloc_ps(0, 0, extra=[(col, QA_PAWN)])
            for r in range(2, 7):
                if is_w:
                    W1_pstruct[feat(WP, sq_rf(r, f)), idx] = QA_PAWN
                else:
                    W1_pstruct[feat(BP, flip_sq(sq_rf(r, f))), idx] = QA_PAWN
            for r in range(1, 7):
                for df in (-1, 0, 1):
                    nf = f + df
                    if 0 <= nf < 8:
                        if is_w:
                            W1_pstruct[feat(BP, sq_rf(r, nf)), idx] = -2 * QA_PAWN
                        else:
                            W1_pstruct[feat(WP, flip_sq(sq_rf(r, nf))), idx] = -2 * QA_PAWN

    assert cur == H_PSTRUCT, f"Expected {H_PSTRUCT} pawn struct units, used {cur}"
    return W1_psq, b1_psq, W1_pstruct, b1_pstruct, W_pstruct_out


# =============================================================================
# Layer 1D: Compact HalfKAv2_hm King-Perspective Block (32 x 768 x 48)
# =============================================================================
def build_w1_k():
    W1_k = np.zeros((NUM_KB, IN_DIM, H_K), dtype=np.int16)
    b1_k = np.zeros((NUM_KB, H_K), dtype=np.int16)
    W_k_out = np.zeros((H_K, 3), dtype=np.int16)  # 0:mg, 1:eg, 2:unstop_passer_cnt

    # Unit 0: k_mg_lin (0.5 + cp/384 -> cp = 384*(u - 0.5))
    # Unit 1: k_eg_lin (0.5 + cp/384 -> cp = 384*(u - 0.5))
    W_k_out[0, 0] = 384
    W_k_out[1, 1] = 384

    # Unit 15: intact 3-pawn shield bonus (+16 MG)
    W_k_out[14, 0] = -14
    W_k_out[15, 0] = 14

    # Units 16..31: Own advanced passed pawn (ranks 5..7) + own king closeness (EG bonus)
    # 16..23: ranks 5..6 (+28 EG), 24..31: rank 7 (+44 EG)
    for i in range(8):
        W_k_out[16 + i, 1] = 20
        W_k_out[24 + i, 1] = 32
    # Units 32..39: Enemy advanced passer outside own king square (-80 EG!)
    for i in range(8):
        W_k_out[32 + i, 1] = -18
        W_k_out[32 + i, 2] = 1
    # Units 40..47: Enemy advanced passer + own king distance penalty (-36 EG)
    for i in range(8):
        W_k_out[40 + i, 1] = -24

    for kb in range(NUM_KB):
        kr = kb // 4
        kf = 4 + (kb % 4)  # canonical king file 4..7 (e..h)
        ksq = sq_rf(kr, kf)

        # Units 0, 1 centered at 0.5
        b1_k[kb, 0] = QA_K // 2
        b1_k[kb, 1] = QA_K // 2

        # --- Unit 0 (k_mg_lin): Shelter, Storm, Enemy Tropism, Own Defenders ---
        kfiles = [f for f in (kf - 1, kf, kf + 1) if 0 <= f < 8]
        if kr <= 1:
            for f in kfiles:
                # Own shelter pawns
                if kr + 1 <= 6:
                    W1_k[kb, feat(WP, sq_rf(kr + 1, f)), 0] += round((14 if f == kf else 10) * QA_K / 384)
                if kr + 2 <= 6:
                    W1_k[kb, feat(WP, sq_rf(kr + 2, f)), 0] += round((8 if f == kf else 6) * QA_K / 384)
                # Enemy storm pawns
                for er, pen in ((kr + 2, -14), (kr + 3, -8), (kr + 4, -3)):
                    if 1 <= er <= 6:
                        W1_k[kb, feat(BP, sq_rf(er, f)), 0] += round(pen * QA_K / 384)
            # Own defenders (minor + Q/R) near castled king (1 unit = 6 cp)
            for sq in range(64):
                d = cheb_dist(sq, ksq)
                if d <= 2:
                    W1_k[kb, feat(WN, sq), 0] += round(6 * QA_K / 384)
                    W1_k[kb, feat(WB, sq), 0] += round(6 * QA_K / 384)
                    W1_k[kb, feat(WR, sq), 0] += round(6 * QA_K / 384)
                    W1_k[kb, feat(WQ, sq), 0] += round(12 * QA_K / 384)
                elif d == 3:
                    W1_k[kb, feat(WQ, sq), 0] += round(6 * QA_K / 384)
                # Enemy queen/rook/minor tropism
                if d <= 2:
                    W1_k[kb, feat(BQ, sq), 0] += round(-18 * QA_K / 384)
                    W1_k[kb, feat(BR, sq), 0] += round(-12 * QA_K / 384)
                    W1_k[kb, feat(BN, sq), 0] += round(-6 * QA_K / 384)
                    W1_k[kb, feat(BB, sq), 0] += round(-6 * QA_K / 384)
                elif d == 3:
                    W1_k[kb, feat(BQ, sq), 0] += round(-6 * QA_K / 384)
                    W1_k[kb, feat(BN, sq), 0] += round(-6 * QA_K / 384)

        # --- Unit 1 (k_eg_lin): Endgame King Proximity to Pawns ---
        for sq in range(8, 56):
            d = cheb_dist(sq, ksq)
            pr = sq >> 3
            # Own king close to own advanced pawns
            if pr >= 3:
                bonus = max(0, (5 - d)) * (2 if pr == 3 else (4 if pr == 4 else 6))
                W1_k[kb, feat(WP, sq), 1] += round(bonus * QA_K / 384)
            # Own king close to enemy pawns (attacking/blockading)
            ebonus = max(0, (4 - d)) * (2 if pr >= 4 else 4)
            W1_k[kb, feat(BP, sq), 1] += round(ebonus * QA_K / 384)

        # --- Unit 2: k_mopup ([0, 1] — drives enemy king to corner & brings own king close) ---
        for eksq in range(64):
            er, ef = eksq >> 3, eksq & 7
            cd = max(abs(er - 3.5), abs(ef - 3.5))  # 0.5..3.5
            cmd = abs(er - 3.5) + abs(ef - 3.5)     # 1..7
            dkk = manh_dist(ksq, eksq)              # 1..14
            mop = int(round((cmd * 10.0 + cd * 6.0 + max(0, 14 - dkk) * 4.5)))  # ~10..154
            W1_k[kb, feat(BK, eksq), 2] = min(QA_K, int(round(mop * QA_K / 160.0)))

        # --- Unit 3: k_shelter_weak ([0, 1] — feeds directly into Layer 4 Quadratic King Safety!) ---
        if kr <= 1:
            # Start with base weakness 0.96, reduced by shelter pawns on king's 3 files
            b1_k[kb, 3] = int(round(0.96 * QA_K))
            for f in kfiles:
                w1 = 0.32 if f == kf else 0.28
                w2 = 0.17 if f == kf else 0.14
                if kr + 1 <= 6:
                    W1_k[kb, feat(WP, sq_rf(kr + 1, f)), 3] -= int(round(w1 * QA_K))
                if kr + 2 <= 6:
                    W1_k[kb, feat(WP, sq_rf(kr + 2, f)), 3] -= int(round(w2 * QA_K))
                # Extra penalty for pushed g4/g5 or f4/f5 in front of castled king
                if kf >= 5 and f in (5, 6, 7):
                    for pr, pen in ((3, 0.16 if f == 6 else 0.08), (4, 0.20 if f == 6 else 0.10)):
                        W1_k[kb, feat(WP, sq_rf(pr, f)), 3] += int(round(pen * QA_K))
        else:
            # Exposed king on rank >= 3 in middlegame!
            b1_k[kb, 3] = QA_K

        # --- Unit 4: k_pawn_storm ([0, 1] — enemy pawns advancing on king's 3 files) ---
        if kr <= 1:
            for f in kfiles:
                for er, wt in ((kr + 2, 0.45), (kr + 3, 0.28), (kr + 4, 0.12)):
                    if 1 <= er <= 6:
                        W1_k[kb, feat(BP, sq_rf(er, f)), 4] += int(round(wt * QA_K))

        # --- Unit 5: k_opp_castling ([0, 1]) ---
        if kr <= 1 and kf >= 5:
            for eksq in range(64):
                er, ef = eksq >> 3, eksq & 7
                if er >= 6 and ef <= 3:
                    W1_k[kb, feat(BK, eksq), 5] = QA_K

        # --- Unit 6: k_uncastled_center ([0, 1]) ---
        if (kr == 0 and kf == 4) or kr >= 2:
            b1_k[kb, 6] = QA_K if kr >= 2 else int(round(0.65 * QA_K))

        # --- Unit 7: k_back_rank ([0, 1] — king trapped on rank 1 behind 3 pawns on rank 2) ---
        if kr == 0 and kf >= 5:
            b1_k[kb, 7] = -2 * QA_K
            for f in kfiles:
                W1_k[kb, feat(WP, sq_rf(1, f)), 7] = QA_K

        # --- Units 8..10: Missing own pawn on king's 3 files (left, center, right) ---
        for slot, df in enumerate((-1, 0, 1)):
            f = kf + df
            if 0 <= f < 8:
                b1_k[kb, 8 + slot] = QA_K
                for pr in range(1, 7):
                    W1_k[kb, feat(WP, sq_rf(pr, f)), 8 + slot] = -QA_K

        # --- Units 11..13: Enemy heavy piece on open/semi-open king file (3 files) ---
        for slot, df in enumerate((-1, 0, 1)):
            f = kf + df
            if 0 <= f < 8:
                for pr in range(0, 8):
                    W1_k[kb, feat(BR, sq_rf(pr, f)), 11 + slot] = QA_K
                    W1_k[kb, feat(BQ, sq_rf(pr, f)), 11 + slot] = QA_K
                for pr in range(1, 7):
                    W1_k[kb, feat(WP, sq_rf(pr, f)), 11 + slot] = -2 * QA_K

        # --- Unit 14: Broken fianchetto hole (g3 without g2 & without WB on g2) ---
        if kr == 0 and kf >= 6:
            W1_k[kb, feat(WP, sq_rf(2, 6)), 14] = QA_K
            W1_k[kb, feat(WP, sq_rf(1, 6)), 14] = -2 * QA_K
            W1_k[kb, feat(WB, sq_rf(1, 6)), 14] = -2 * QA_K

        # --- Unit 15: Intact 3-pawn shield bonus (f2+g2+h2 or f2+g2+h3) ---
        if kr == 0 and kf >= 6:
            b1_k[kb, 15] = -2 * QA_K
            W1_k[kb, feat(WP, sq_rf(1, 5)), 15] = QA_K
            W1_k[kb, feat(WP, sq_rf(1, 6)), 15] = QA_K
            W1_k[kb, feat(WP, sq_rf(1, 7)), 15] = QA_K
            W1_k[kb, feat(WP, sq_rf(2, 7)), 15] = QA_K // 2

        # --- Units 16..23: Own passed pawn on ranks 5..6 + own king closeness ---
        # --- Units 24..31: Own passed pawn on rank 7 + own king closeness ---
        for f in range(8):
            # Ranks 5..6 (r=4,5)
            u1 = 16 + f
            for r in (4, 5):
                sq = sq_rf(r, f)
                d = cheb_dist(ksq, sq + 8)
                closeness = max(0, 5 - d)  # 0..4
                W1_k[kb, feat(WP, sq), u1] = int(round((closeness / 4.0) * QA_K))
            for rr in range(5, 7):
                for df in (-1, 0, 1):
                    nf = f + df
                    if 0 <= nf < 8:
                        W1_k[kb, feat(BP, sq_rf(rr, nf)), u1] = -2 * QA_K

            # Rank 7 (r=6)
            u2 = 24 + f
            sq = sq_rf(6, f)
            d = cheb_dist(ksq, sq + 8)
            closeness = max(0, 5 - d)
            W1_k[kb, feat(WP, sq), u2] = int(round((closeness / 4.0) * QA_K))

        # --- Units 32..39: Enemy advanced passer outside own king square (rule of square!) ---
        # --- Units 40..47: Enemy advanced passer + own king distance penalty ---
        for f in range(8):
            u_unstop = 32 + f
            u_dist = 40 + f
            for r in (1, 2, 3):  # Black pawn on rank 2, 3, 4 (0-indexed 1, 2, 3) -> promo at rank 0
                sq = sq_rf(r, f)
                promo_sq = sq_rf(0, f)
                steps_to_promo = r
                dk = cheb_dist(ksq, promo_sq)
                if dk > steps_to_promo + 1:
                    W1_k[kb, feat(BP, sq), u_unstop] = QA_K
                W1_k[kb, feat(BP, sq), u_dist] = min(QA_K, int(round((max(0, dk - 1) / 6.0) * QA_K)))
            # Only fires if enemy pawn is actually passed (no own pawns ahead toward rank 0)
            for rr in range(1, 4):
                for df in (-1, 0, 1):
                    nf = f + df
                    if 0 <= nf < 8:
                        W1_k[kb, feat(WP, sq_rf(rr, nf)), u_unstop] = -2 * QA_K
                        W1_k[kb, feat(WP, sq_rf(rr, nf)), u_dist] = -2 * QA_K

    return W1_k, b1_k, W_k_out


# =============================================================================
# Layer 2: General-Purpose Sparse Bilinear Ray-Attention + Concave Mobility MLP
# =============================================================================
def build_layer2(pair_to_idx):
    """
    Output planes (18 total):
      0..4:   att_WN, att_WB, att_WR, att_WQ, att_WK  (cnt_group = 0 -> w_any, w_by2)
      5..9:   att_BN, att_BB, att_BR, att_BQ, att_BK  (cnt_group = 1 -> b_any, b_by2)
      10, 11: chk_orth_on_BK, chk_diag_on_BK          (cnt_group = -1)
      12, 13: chk_orth_on_WK, chk_diag_on_WK          (cnt_group = -1)
      14, 15: chk_N_on_BK, chk_N_on_WK                (cnt_group = -1)
      16, 17: kring_B, kring_W                        (cnt_group = -1)
    """
    l2_cnt_group = np.array([
        0, 0, 0, 0, 0,
        1, 1, 1, 1, 1,
        -1, -1, -1, -1, -1, -1, -1, -1
    ], dtype=np.int8)

    l2_mob_slot = np.full((IN_DIM,), -1, dtype=np.int8)
    mob_piece_to_slot = {WN: 0, WB: 1, WR: 2, WQ: 3, BN: 4, BB: 5, BR: 6, BQ: 7}
    for p, sl in mob_piece_to_slot.items():
        for sq in range(64):
            l2_mob_slot[feat(p, sq)] = sl

    # Safe square spatial plane index (from Stage 3A pre-L2 safe planes: 0=safe_W, 1=safe_B)
    l2_mob_safe_ch = np.array([0, 0, 0, 0, 1, 1, 1, 1], dtype=np.uint8)

    ptr = [0]
    dst_list = []
    plane_list = []
    ray_list = []
    mflag_list = []

    def add_edge(dst, pl, ray_idx_1based, mob_flag):
        dst_list.append(dst)
        plane_list.append(pl)
        ray_list.append(ray_idx_1based)
        mflag_list.append(mob_flag)

    def orth_targets(sq):
        r, f = sq >> 3, sq & 7
        res = []
        for nr in range(8):
            if nr != r:
                res.append(nr * 8 + f)
        for nf in range(8):
            if nf != f:
                res.append(r * 8 + nf)
        return res

    def diag_targets(sq):
        r, f = sq >> 3, sq & 7
        res = []
        for dr, df in ((-1, -1), (-1, 1), (1, -1), (1, 1)):
            nr, nf = r + dr, f + df
            while 0 <= nr < 8 and 0 <= nf < 8:
                res.append(nr * 8 + nf)
                nr += dr
                nf += df
        return res

    for f_idx in range(IN_DIM):
        p = f_idx // 64
        sq = f_idx % 64
        if p in (WN, BN):
            pl = 0 if p == WN else 5
            for t in knight_targets(sq):
                add_edge(t, pl, 0, 1)
        elif p in (WB, BB):
            pl = 1 if p == WB else 6
            for t in diag_targets(sq):
                r_idx = pair_to_idx.get((sq, t), -1) + 1  # 0 if adjacent, 1..518 if ray
                add_edge(t, pl, r_idx, 1)
        elif p in (WR, BR):
            pl = 2 if p == WR else 7
            for t in orth_targets(sq):
                r_idx = pair_to_idx.get((sq, t), -1) + 1
                add_edge(t, pl, r_idx, 1)
        elif p in (WQ, BQ):
            pl = 3 if p == WQ else 8
            for t in orth_targets(sq) + diag_targets(sq):
                r_idx = pair_to_idx.get((sq, t), -1) + 1
                add_edge(t, pl, r_idx, 1)
        elif p == WK:
            # King attacks (plane 4), orth check rays on WK (12), diag check rays on WK (13),
            # knight checks on WK (15), king ring W (17)
            for t in king_targets(sq):
                add_edge(t, 4, 0, 0)
            for t in orth_targets(sq):
                r_idx = pair_to_idx.get((sq, t), -1) + 1
                add_edge(t, 12, r_idx, 0)
            for t in diag_targets(sq):
                r_idx = pair_to_idx.get((sq, t), -1) + 1
                add_edge(t, 13, r_idx, 0)
            for t in knight_targets(sq):
                add_edge(t, 15, 0, 0)
            for t in king_ring_squares(sq, 0):
                add_edge(t, 17, 0, 0)
        elif p == BK:
            # King attacks (plane 9), orth check rays on BK (10), diag check rays on BK (11),
            # knight checks on BK (14), king ring B (16)
            for t in king_targets(sq):
                add_edge(t, 9, 0, 0)
            for t in orth_targets(sq):
                r_idx = pair_to_idx.get((sq, t), -1) + 1
                add_edge(t, 10, r_idx, 0)
            for t in diag_targets(sq):
                r_idx = pair_to_idx.get((sq, t), -1) + 1
                add_edge(t, 11, r_idx, 0)
            for t in knight_targets(sq):
                add_edge(t, 14, 0, 0)
            for t in king_ring_squares(sq, 1):
                add_edge(t, 16, 0, 0)
        ptr.append(len(dst_list))

    # --- 3-Segment Concave Mobility MLPs (per piece slot 0..7) ---
    # f(m) = b_out + sum_{k=0..2} w_out[k] * clip(w1[k]*m + b1[k], 0, 1)
    # Piece-wise linear knots: (0, y0) -> (k1, y1) -> (k2, y2) -> (k3, y3)
    def make_pwl(knots_x, knots_mg, knots_eg, sign):
        k1, k2, k3 = knots_x
        w1 = [1.0 / k1, 1.0 / (k2 - k1), 1.0 / (k3 - k2)]
        b1 = [0.0, -k1 / (k2 - k1), -k2 / (k3 - k2)]
        b_mg = sign * knots_mg[0]
        w_mg = [sign * (knots_mg[1] - knots_mg[0]),
                sign * (knots_mg[2] - knots_mg[1]),
                sign * (knots_mg[3] - knots_mg[2])]
        b_eg = sign * knots_eg[0]
        w_eg = [sign * (knots_eg[1] - knots_eg[0]),
                sign * (knots_eg[2] - knots_eg[1]),
                sign * (knots_eg[3] - knots_eg[2])]
        return w1, b1, w_mg, b_mg, w_eg, b_eg

    # Centered near 0 at average mobility, with steep trap penalty & smooth upper taper
    MOB_SPECS = [
        # Knight (0..8)
        ((2.0, 5.0, 8.0), (-32.0, -8.0, 8.0, 18.0), (-38.0, -12.0, 8.0, 16.0)),
        # Bishop (0..13)
        ((3.0, 7.0, 13.0), (-28.0, -6.0, 10.0, 28.0), (-34.0, -8.0, 12.0, 36.0)),
        # Rook (0..14)
        ((3.0, 8.0, 14.0), (-28.0, -8.0, 8.0, 22.0), (-38.0, -10.0, 18.0, 56.0)),
        # Queen (0..27)
        ((6.0, 15.0, 27.0), (-16.0, -4.0, 8.0, 22.0), (-24.0, -6.0, 14.0, 44.0)),
    ]

    W_mob_1 = np.zeros((8, 3), dtype=np.float32)
    b_mob_1 = np.zeros((8, 3), dtype=np.float32)
    W_mob_mg = np.zeros((8, 3), dtype=np.float32)
    b_mob_mg = np.zeros((8,), dtype=np.float32)
    W_mob_eg = np.zeros((8, 3), dtype=np.float32)
    b_mob_eg = np.zeros((8,), dtype=np.float32)

    for pt_i in range(4):
        kx, kmg, keg = MOB_SPECS[pt_i]
        for color, sign in ((0, 1.0), (1, -1.0)):
            sl = color * 4 + pt_i
            w1, b1, wmg, bmg, weg, beg = make_pwl(kx, kmg, keg, sign)
            W_mob_1[sl] = w1
            b_mob_1[sl] = b1
            W_mob_mg[sl] = wmg
            b_mob_mg[sl] = bmg
            W_mob_eg[sl] = weg
            b_mob_eg[sl] = beg

    return (
        np.array(ptr, dtype=np.int32),
        np.array(dst_list, dtype=np.uint8),
        np.array(plane_list, dtype=np.uint8),
        np.array(ray_list, dtype=np.uint16),
        np.array(mflag_list, dtype=np.uint8),
        l2_cnt_group,
        l2_mob_slot,
        l2_mob_safe_ch,
        W_mob_1, b_mob_1, W_mob_mg, b_mob_mg, W_mob_eg, b_mob_eg,
    )


# =============================================================================
# Layer 3: Two-Stage Spatial 1x1 Conv (ClippedReLU[0,1]) + Global Sum-Pooling
# =============================================================================
# Spatial channel indices Z[0..71]:
#   0..11:  raw x[0..11] (WP, WN, WB, WR, WQ, WK, BP, BN, BB, BR, BQ, BK)
#   12..27: h1_psq[0..15]:
Z_ATT_WP, Z_ATT_BP = 12, 13
Z_ATT2_WP, Z_ATT2_BP = 14, 15
Z_PASS_W, Z_PASS_B = 16, 17
Z_PSTOP_W, Z_PSTOP_B = 18, 19
Z_OUT_W, Z_OUT_B = 20, 21
Z_NOWP_F, Z_NOBP_F = 22, 23
Z_LOW_WP, Z_LOW_BP = 24, 25
Z_ADVPSTOP_W, Z_ADVPSTOP_B = 26, 27
#   28..45: h2_sq[0..17]:
Z_ATT_WN, Z_ATT_WB, Z_ATT_WR, Z_ATT_WQ, Z_ATT_WK = 28, 29, 30, 31, 32
Z_ATT_BN, Z_ATT_BB, Z_ATT_BR, Z_ATT_BQ, Z_ATT_BK = 33, 34, 35, 36, 37
Z_CHK_ORTH_BK, Z_CHK_DIAG_BK = 38, 39
Z_CHK_ORTH_WK, Z_CHK_DIAG_WK = 40, 41
Z_CHK_N_BK, Z_CHK_N_WK = 42, 43
Z_KRING_B, Z_KRING_W = 44, 45
#   46..49: exact Layer-2 count >= 1 and count >= 2:
Z_ATT_W_ANY, Z_ATT_W_BY2 = 46, 47
Z_ATT_B_ANY, Z_ATT_B_BY2 = 48, 49
#   50..54: constant spatial masks (stored in weights.npz as Z_const[5, 64]!):
Z_CENTER_W, Z_CENTER_B = 50, 51
Z_RANK7_W, Z_RANK2_B = 52, 53
Z_CENTER4 = 54
#   55..76: Stage-3A derived channels (22 channels):
Z_OCC_W, Z_OCC_B, Z_OCC_ALL = 55, 56, 57
Z_W_NONPAWN, Z_B_NONPAWN = 58, 59
Z_W_MINOR, Z_B_MINOR = 60, 61
Z_ATT_W_MINOR, Z_ATT_B_MINOR = 62, 63
Z_ATT_W_NONK, Z_ATT_B_NONK = 64, 65
Z_CHK_Q_BK, Z_CHK_Q_WK = 66, 67
Z_W_HEAVY, Z_B_HEAVY = 68, 69
Z_ATT_W_DEF, Z_ATT_B_DEF = 70, 71
Z_ATT_W_ORTH, Z_ATT_W_DIAG, Z_ATT_B_ORTH, Z_ATT_B_DIAG = 72, 73, 74, 75
Z_UNUSED_76 = 76


def build_layer3():
    # Static spatial masks Z_const[5, 64]
    Z_const = np.zeros((5, 64), dtype=np.uint8)
    for r in (1, 2, 3):  # ranks 2..4
        for f in (2, 3, 4, 5):  # files c..f
            Z_const[0, sq_rf(r, f)] = 1
            Z_const[1, flip_sq(sq_rf(r, f))] = 1
    for f in range(8):
        Z_const[2, sq_rf(6, f)] = 1  # rank 7
        Z_const[3, sq_rf(1, f)] = 1  # rank 2
    for r in (3, 4):  # central 4 squares d4, e4, d5, e5
        for f in (3, 4):
            Z_const[4, sq_rf(r, f)] = 1

    # Pre-L2 safe_W & safe_B 1x1 conv over raw x[0..11] + h1_psq[0..15] (28 channels):
    # safe_W = clip1(1 - att_BP - WK - WQ - low_WP)
    # safe_B = clip1(1 - att_WP - BK - BQ - low_BP)
    W_safe = np.zeros((2, 28), dtype=np.int8)
    b_safe = np.array([1, 1], dtype=np.int8)
    for c in (WK, WQ, Z_ATT_BP, Z_LOW_WP):
        W_safe[0, c] = -1
    for c in (BK, BQ, Z_ATT_WP, Z_LOW_BP):
        W_safe[1, c] = -1

    # Stage 3A: W3a[18, 54] (int8), b3a[18] (int8) -> derived spatial channels 54..71
    W3a = np.zeros((C_Z_DERIVED, C_Z_BASE), dtype=np.int8)
    b3a = np.zeros((C_Z_DERIVED,), dtype=np.int8)

    def set_or(out_z, inputs):
        row = out_z - C_Z_BASE
        for c in inputs:
            W3a[row, c] = 1
        b3a[row] = 0

    set_or(Z_OCC_W, [WP, WN, WB, WR, WQ, WK])
    set_or(Z_OCC_B, [BP, BN, BB, BR, BQ, BK])
    set_or(Z_OCC_ALL, list(range(12)))
    set_or(Z_W_NONPAWN, [WN, WB, WR, WQ])
    set_or(Z_B_NONPAWN, [BN, BB, BR, BQ])
    set_or(Z_W_MINOR, [WN, WB])
    set_or(Z_B_MINOR, [BN, BB])
    set_or(Z_ATT_W_MINOR, [Z_ATT_WN, Z_ATT_WB])
    set_or(Z_ATT_B_MINOR, [Z_ATT_BN, Z_ATT_BB])
    set_or(Z_ATT_W_NONK, [Z_ATT_WP, Z_ATT_WN, Z_ATT_WB, Z_ATT_WR, Z_ATT_WQ])
    set_or(Z_ATT_B_NONK, [Z_ATT_BP, Z_ATT_BN, Z_ATT_BB, Z_ATT_BR, Z_ATT_BQ])
    set_or(Z_CHK_Q_BK, [Z_CHK_ORTH_BK, Z_CHK_DIAG_BK])
    set_or(Z_CHK_Q_WK, [Z_CHK_ORTH_WK, Z_CHK_DIAG_WK])
    set_or(Z_W_HEAVY, [WR, WQ])
    set_or(Z_B_HEAVY, [BR, BQ])
    set_or(Z_ATT_W_DEF, [Z_ATT_WP, Z_ATT_WN, Z_ATT_WB])
    set_or(Z_ATT_B_DEF, [Z_ATT_BP, Z_ATT_BN, Z_ATT_BB])
    set_or(Z_ATT_W_ORTH, [Z_ATT_WR, Z_ATT_WQ])
    set_or(Z_ATT_W_DIAG, [Z_ATT_WB, Z_ATT_WQ])
    set_or(Z_ATT_B_ORTH, [Z_ATT_BR, Z_ATT_BQ])
    set_or(Z_ATT_B_DIAG, [Z_ATT_BB, Z_ATT_BQ])

    # Stage 3B: W3b[80, 72] (int8), b3b[80] (int8) -> 40 symmetric W/B pairs!
    W3b = np.zeros((C3_OUT, C_Z_TOTAL), dtype=np.int8)
    b3b = np.zeros((C3_OUT,), dtype=np.int8)

    def set_and_pair(pair_idx, w_pos, w_neg, b_pos, b_neg):
        rw = pair_idx * 2
        rb = pair_idx * 2 + 1
        b3b[rw] = 1 - len(w_pos)
        for c in w_pos:
            W3b[rw, c] = 1
        for c in w_neg:
            W3b[rw, c] = -1
        b3b[rb] = 1 - len(b_pos)
        for c in b_pos:
            W3b[rb, c] = 1
        for c in b_neg:
            W3b[rb, c] = -1

    # --- Group A: Exact Threats & Hanging Pieces (pairs 0..11) ---
    # 0: Hanging enemy non-pawn piece
    set_and_pair(0, [Z_B_NONPAWN, Z_ATT_W_ANY], [Z_ATT_B_ANY],
                    [Z_W_NONPAWN, Z_ATT_B_ANY], [Z_ATT_W_ANY])
    # 1: Pawn threat on enemy minor
    set_and_pair(1, [Z_B_MINOR, Z_ATT_WP], [],
                    [Z_W_MINOR, Z_ATT_BP], [])
    # 2: Pawn threat on enemy rook
    set_and_pair(2, [BR, Z_ATT_WP], [],
                    [WR, Z_ATT_BP], [])
    # 3: Pawn threat on enemy queen
    set_and_pair(3, [BQ, Z_ATT_WP], [],
                    [WQ, Z_ATT_BP], [])
    # 4: Minor threat on enemy rook
    set_and_pair(4, [BR, Z_ATT_W_MINOR], [],
                    [WR, Z_ATT_B_MINOR], [])
    # 5: Minor threat on enemy queen
    set_and_pair(5, [BQ, Z_ATT_W_MINOR], [],
                    [WQ, Z_ATT_B_MINOR], [])
    # 6: Rook threat on enemy queen
    set_and_pair(6, [BQ, Z_ATT_WR], [],
                    [WQ, Z_ATT_BR], [])
    # 7: Minor threat on enemy minor not pawn-defended
    set_and_pair(7, [Z_B_MINOR, Z_ATT_W_MINOR], [Z_ATT_BP],
                    [Z_W_MINOR, Z_ATT_B_MINOR], [Z_ATT_WP])
    # 8: Rook threat on enemy minor not pawn-defended & not twice-defended
    set_and_pair(8, [Z_B_MINOR, Z_ATT_WR], [Z_ATT_BP, Z_ATT_B_BY2],
                    [Z_W_MINOR, Z_ATT_BR], [Z_ATT_WP, Z_ATT_W_BY2])
    # 9: King threat on undefended enemy piece/pawn (huge in EG!)
    set_and_pair(9, [Z_OCC_B, Z_ATT_WK], [Z_ATT_B_ANY],
                    [Z_OCC_W, Z_ATT_BK], [Z_ATT_W_ANY])
    # 10: Twice-attacked enemy non-pawn not pawn-defended & not twice-defended
    set_and_pair(10, [Z_B_NONPAWN, Z_ATT_W_BY2], [Z_ATT_BP, Z_ATT_B_BY2],
                     [Z_W_NONPAWN, Z_ATT_B_BY2], [Z_ATT_WP, Z_ATT_W_BY2])
    # 11: Hanging enemy pawn
    set_and_pair(11, [BP, Z_ATT_W_ANY], [Z_ATT_B_ANY],
                     [WP, Z_ATT_B_ANY], [Z_ATT_W_ANY])

    # --- Group B: Exact Ray-Blocked King-Zone Attackers, Weak Squares & Safe Checks (pairs 12..23) ---
    # 12: Knight attacking enemy king ring
    set_and_pair(12, [Z_KRING_B, Z_ATT_WN], [],
                     [Z_KRING_W, Z_ATT_BN], [])
    # 13: Bishop attacking enemy king ring
    set_and_pair(13, [Z_KRING_B, Z_ATT_WB], [],
                     [Z_KRING_W, Z_ATT_BB], [])
    # 14: Rook attacking enemy king ring
    set_and_pair(14, [Z_KRING_B, Z_ATT_WR], [],
                     [Z_KRING_W, Z_ATT_BR], [])
    # 15: Queen attacking enemy king ring
    set_and_pair(15, [Z_KRING_B, Z_ATT_WQ], [],
                     [Z_KRING_W, Z_ATT_BQ], [])
    # 16: Weak enemy king-ring square (attacked by us, defended ONLY by enemy king or undefended!)
    set_and_pair(16, [Z_KRING_B, Z_ATT_W_ANY], [Z_ATT_B_NONK],
                     [Z_KRING_W, Z_ATT_B_ANY], [Z_ATT_W_NONK])
    # 17: Safe Knight check
    set_and_pair(17, [Z_CHK_N_BK, Z_ATT_WN], [Z_OCC_W, Z_ATT_B_ANY],
                     [Z_CHK_N_WK, Z_ATT_BN], [Z_OCC_B, Z_ATT_W_ANY])
    # 18: Safe Bishop check
    set_and_pair(18, [Z_CHK_DIAG_BK, Z_ATT_WB], [Z_OCC_W, Z_ATT_B_ANY],
                     [Z_CHK_DIAG_WK, Z_ATT_BB], [Z_OCC_B, Z_ATT_W_ANY])
    # 19: Safe Rook check
    set_and_pair(19, [Z_CHK_ORTH_BK, Z_ATT_WR], [Z_OCC_W, Z_ATT_B_ANY],
                     [Z_CHK_ORTH_WK, Z_ATT_BR], [Z_OCC_B, Z_ATT_W_ANY])
    # 20: Safe Queen check
    set_and_pair(20, [Z_CHK_Q_BK, Z_ATT_WQ], [Z_OCC_W, Z_ATT_B_ANY],
                     [Z_CHK_Q_WK, Z_ATT_BQ], [Z_OCC_B, Z_ATT_W_ANY])
    # 21: Contact / Supported Safe Queen Check (on weak king-ring square, supported by >=2!)
    set_and_pair(21, [Z_KRING_B, Z_CHK_Q_BK, Z_ATT_WQ, Z_ATT_W_BY2], [Z_OCC_W, Z_ATT_B_NONK],
                     [Z_KRING_W, Z_CHK_Q_WK, Z_ATT_BQ, Z_ATT_B_BY2], [Z_OCC_B, Z_ATT_W_NONK])
    # 22: Supported Safe Rook Check (on weak king-ring square, supported by >=2!)
    set_and_pair(22, [Z_KRING_B, Z_CHK_ORTH_BK, Z_ATT_WR, Z_ATT_W_BY2], [Z_OCC_W, Z_ATT_B_NONK],
                     [Z_KRING_W, Z_CHK_ORTH_WK, Z_ATT_BR, Z_ATT_B_BY2], [Z_OCC_B, Z_ATT_W_NONK])
    # 23: Own king-ring defenders (pawn+minor defending own king ring)
    set_and_pair(23, [Z_KRING_W, Z_ATT_W_DEF], [],
                     [Z_KRING_B, Z_ATT_B_DEF], [])

    # --- Group C: Positional Coordination, Outposts, Rooks, Passed-Pawn Path Control, Space (pairs 24..39) ---
    # 24: Knight on exact outpost
    set_and_pair(24, [WN, Z_OUT_W], [], [BN, Z_OUT_B], [])
    # 25: Bishop on exact outpost
    set_and_pair(25, [WB, Z_OUT_W], [], [BB, Z_OUT_B], [])
    # 26: Pawn-protected minor
    set_and_pair(26, [Z_W_MINOR, Z_ATT_WP], [], [Z_B_MINOR, Z_ATT_BP], [])
    # 27: Rook on semi-open file
    set_and_pair(27, [WR, Z_NOWP_F], [], [BR, Z_NOBP_F], [])
    # 28: Rook on open file (extra on top of semi-open)
    set_and_pair(28, [WR, Z_NOWP_F, Z_NOBP_F], [], [BR, Z_NOBP_F, Z_NOWP_F], [])
    # 29: Rook battery (own rook defending own rook/queen)
    set_and_pair(29, [Z_W_HEAVY, Z_ATT_WR], [], [Z_B_HEAVY, Z_ATT_BR], [])
    # 30: Rook on 7th rank
    set_and_pair(30, [WR, Z_RANK7_W], [], [BR, Z_RANK2_B], [])
    # 31: Passed pawn blocked on stop square
    set_and_pair(31, [Z_PSTOP_W, Z_OCC_ALL], [], [Z_PSTOP_B, Z_OCC_ALL], [])
    # 32: Passed pawn stop square safe & controlled by us
    set_and_pair(32, [Z_PSTOP_W, Z_ATT_W_ANY], [Z_ATT_B_ANY],
                     [Z_PSTOP_B, Z_ATT_B_ANY], [Z_ATT_W_ANY])
    # 33: Passed pawn stop square controlled by enemy
    set_and_pair(33, [Z_PSTOP_W, Z_ATT_B_ANY], [Z_ATT_W_ANY],
                     [Z_PSTOP_B, Z_ATT_W_ANY], [Z_ATT_B_ANY])
    # 34: Advanced (6th/7th) passed pawn stop square safe & unblocked
    set_and_pair(34, [Z_ADVPSTOP_W], [Z_OCC_ALL, Z_ATT_B_ANY],
                     [Z_ADVPSTOP_B], [Z_OCC_ALL, Z_ATT_W_ANY])
    # 35: Space control (safe central squares controlled by us)
    set_and_pair(35, [Z_CENTER_W, Z_ATT_W_ANY], [Z_ATT_BP, Z_OCC_W],
                     [Z_CENTER_B, Z_ATT_B_ANY], [Z_ATT_WP, Z_OCC_B])
    # 36: Rook supporting own passed pawn on unobstructed ray
    set_and_pair(36, [Z_PASS_W, Z_ATT_WR], [], [Z_PASS_B, Z_ATT_BR], [])
    # 37: Rook attacking enemy passed pawn on unobstructed ray
    set_and_pair(37, [Z_PASS_B, Z_ATT_WR], [], [Z_PASS_W, Z_ATT_BR], [])
    # 38: Queen on semi-open file
    set_and_pair(38, [WQ, Z_NOWP_F], [], [BQ, Z_NOBP_F], [])
    # 39: Minor attacking enemy pawn undefended by pawns
    set_and_pair(39, [BP, Z_ATT_W_MINOR], [Z_ATT_BP],
                     [WP, Z_ATT_B_MINOR], [Z_ATT_WP])
    # 40: Orthogonal pin / king-line alignment on enemy non-pawn
    set_and_pair(40, [Z_B_NONPAWN, Z_CHK_ORTH_BK, Z_ATT_W_ORTH], [],
                     [Z_W_NONPAWN, Z_CHK_ORTH_WK, Z_ATT_B_ORTH], [])
    # 41: Diagonal pin / king-line alignment on enemy non-pawn
    set_and_pair(41, [Z_B_NONPAWN, Z_CHK_DIAG_BK, Z_ATT_W_DIAG], [],
                     [Z_W_NONPAWN, Z_CHK_DIAG_WK, Z_ATT_B_DIAG], [])
    # 42: Restricted enemy non-pawn (attacked by us, defended by enemy, NOT pawn-defended)
    set_and_pair(42, [Z_B_NONPAWN, Z_ATT_W_ANY, Z_ATT_B_ANY], [Z_ATT_BP],
                     [Z_W_NONPAWN, Z_ATT_B_ANY, Z_ATT_W_ANY], [Z_ATT_WP])
    # 43: Weak enemy pawn on semi-open file (no own pawn on file, undefended by enemy pawns)
    set_and_pair(43, [BP, Z_NOWP_F], [Z_ATT_BP],
                     [WP, Z_NOBP_F], [Z_ATT_WP])
    # 44: Active bishop controlling central 4 squares (d4, e4, d5, e5; long-diagonal activity!)
    set_and_pair(44, [Z_CENTER4, Z_ATT_WB], [],
                     [Z_CENTER4, Z_ATT_BB], [])
    # 45: Rook attacking enemy pawn undefended by pawns (semi-open file pressure!)
    set_and_pair(45, [BP, Z_ATT_WR], [Z_ATT_BP],
                     [WP, Z_ATT_BR], [Z_ATT_WP])

    return Z_const, W_safe, b_safe, W3a, b3a, W3b, b3b


# =============================================================================
# Layer 4: Compact 64-Unit Uniform GLU + Linear Skip -> MG/EG Output * Scale
# =============================================================================
# Layout of Layer-4 input vector u[144]:
#   0..19:   h1_lin[0..19] / 64.0
#            (0:mg, 1:eg, 2:phase, 3..7:WP..WQ, 8..12:BP..BQ, 13..16:WBl,WBd,BBl,BBd, 17:W_npm, 18:B_npm, 19:0)
#   20..29:  pstruct_out[0..9] / 64.0
#            (20:pawn_mg, 21:pawn_eg, 22:W_qs_p, 23:W_ks_p, 24:B_qs_p, 25:B_ks_p,
#             26:W_qs_pass, 27:W_ks_pass, 28:B_qs_pass, 29:B_ks_pass)
#   30..41:  h1_k_W[2..13] / 64.0
#            (30:mopup, 31:shelter_weak, 32:storm, 33:opp_castle, 34:uncastled, 35:back_rank,
#             36..38:miss_kfile_0..2, 39..41:heavy_open_kfile_0..2)
#   42..53:  h1_k_B[2..13] / 64.0  (same layout for Black king)
#   54..133: g3[0..79] (40 symmetric W/B pairs: W=54+2*i, B=54+2*i+1)
#   134..139: x_fen[0..5] (134:stm==W, 135..138:castling, 139:halfmove/100)
#   140..141: mob_mg, mob_eg
#   142..143: k_mg, k_eg

U_MG_LIN, U_EG_LIN, U_PHASE = 0, 1, 2
U_WP, U_WN, U_WB, U_WR, U_WQ = 3, 4, 5, 6, 7
U_BP, U_BN, U_BB, U_BR, U_BQ = 8, 9, 10, 11, 12
U_WBL, U_WBD, U_BBL, U_BBD = 13, 14, 15, 16
U_WNPM, U_BNPM = 17, 18
U_WPL, U_WPD, U_BPL, U_BPD = 19, 20, 21, 22
U_CPAWNS = 23

U_PAWN_MG, U_PAWN_EG = 24, 25
U_W_QSP, U_W_KSP, U_B_QSP, U_B_KSP = 26, 27, 28, 29
U_W_QSPASS, U_W_KSPASS, U_B_QSPASS, U_B_KSPASS = 30, 31, 32, 33

U_KW_BASE = 34
U_KW_UNSTOP = 46
U_KB_BASE = 47
U_KB_UNSTOP = 59

def ug3(pair_idx, is_black=0):
    return 60 + pair_idx * 2 + is_black

U_STM = 152
U_CAST_WK, U_CAST_WQ, U_CAST_BK, U_CAST_BQ = 153, 154, 155, 156
U_HM = 157
U_MOB_MG, U_MOB_EG = 158, 159
U_K_MG, U_K_EG = 160, 161


def build_layer4():
    W_out_lin = np.zeros((2, U_DIM), dtype=np.float32)
    b_out_lin = np.zeros((2,), dtype=np.float32)

    W4a = np.zeros((H4_DIM, U_DIM), dtype=np.float32)
    b4a = np.zeros((H4_DIM,), dtype=np.float32)
    W4b = np.zeros((H4_DIM, U_DIM), dtype=np.float32)
    b4b = np.zeros((H4_DIM,), dtype=np.float32)
    W4_out = np.zeros((3, H4_DIM), dtype=np.float32)
    b4_out = np.array([0.0, 0.0, 1.0], dtype=np.float32)

    W_out_lin[0, U_MG_LIN] = 1.0
    W_out_lin[1, U_EG_LIN] = 1.0
    W_out_lin[0, U_PAWN_MG] = 1.0
    W_out_lin[1, U_PAWN_EG] = 1.0
    W_out_lin[0, U_MOB_MG] = 1.0
    W_out_lin[1, U_MOB_EG] = 1.0
    W_out_lin[0, U_K_MG] = 1.0
    W_out_lin[1, U_K_EG] = 1.0

    # Tempo (+16 MG / +9 EG for STM)
    W_out_lin[0, U_STM] = 32.0
    b_out_lin[0] = -16.0
    W_out_lin[1, U_STM] = 18.0
    b_out_lin[1] = -9.0

    # Castling rights small MG flexibility bonus
    W_out_lin[0, U_CAST_WK] = 7.0
    W_out_lin[0, U_CAST_WQ] = 4.0
    W_out_lin[0, U_CAST_BK] = -7.0
    W_out_lin[0, U_CAST_BQ] = -4.0

    def add_g3_lin(pair_idx, mg, eg):
        W_out_lin[0, ug3(pair_idx, 0)] += mg
        W_out_lin[0, ug3(pair_idx, 1)] -= mg
        W_out_lin[1, ug3(pair_idx, 0)] += eg
        W_out_lin[1, ug3(pair_idx, 1)] -= eg

    # True centipawn-scale threats
    add_g3_lin(0, 26.0, 18.0)    # Hanging enemy non-pawn (+28/+20 extra via STM GLU)
    add_g3_lin(1, 46.0, 30.0)    # Pawn threat on enemy minor (+24/+16 extra via STM GLU)
    add_g3_lin(2, 54.0, 36.0)    # Pawn threat on enemy rook
    add_g3_lin(3, 62.0, 40.0)    # Pawn threat on enemy queen
    add_g3_lin(4, 28.0, 20.0)    # Minor threat on enemy rook
    add_g3_lin(5, 32.0, 22.0)    # Minor threat on enemy queen
    add_g3_lin(6, 24.0, 16.0)    # Rook threat on enemy queen
    add_g3_lin(7, 14.0, 10.0)    # Minor threat on undefended-by-pawn minor
    add_g3_lin(8, 16.0, 12.0)    # Rook threat on weakly-defended minor
    add_g3_lin(9, 12.0, 34.0)    # King threat on undefended enemy piece/pawn
    add_g3_lin(10, 18.0, 14.0)   # Twice-attacked overloaded enemy piece
    add_g3_lin(11, 12.0, 16.0)   # Hanging enemy pawn
    add_g3_lin(39, 8.0, 10.0)    # Minor attacking undefended-by-pawn enemy pawn
    add_g3_lin(40, 18.0, 12.0)   # Orthogonal pin / king-line alignment
    add_g3_lin(41, 15.0, 10.0)   # Diagonal pin / king-line alignment
    add_g3_lin(42, 8.0, 6.0)     # Restricted enemy non-pawn
    add_g3_lin(43, 10.0, 12.0)   # Weak enemy pawn on semi-open file
    add_g3_lin(44, 9.0, 11.0)    # Active bishop controlling central 4 squares
    add_g3_lin(45, 10.0, 16.0)   # Rook attacking enemy pawn undefended by pawns

    # Calibrated positional coordination + passed-pawn path control
    add_g3_lin(24, 28.0, 18.0)   # Knight outpost
    add_g3_lin(25, 16.0, 12.0)   # Bishop outpost
    add_g3_lin(26, 9.0, 6.0)     # Pawn-protected minor
    add_g3_lin(27, 12.0, 8.0)    # Rook on semi-open file
    add_g3_lin(28, 16.0, 8.0)    # Rook on open file (+28 MG total)
    add_g3_lin(29, 10.0, 6.0)    # Rook battery
    add_g3_lin(30, 16.0, 22.0)   # Rook on 7th rank
    add_g3_lin(31, -10.0, -22.0) # Passed pawn blocked on stop square
    add_g3_lin(32, 10.0, 20.0)   # Passed pawn stop square safe and controlled by us
    add_g3_lin(33, -8.0, -16.0)  # Passed pawn stop square controlled by enemy
    add_g3_lin(34, 14.0, 30.0)   # Advanced 6th/7th passed pawn stop safe and free
    add_g3_lin(36, 10.0, 24.0)   # Rook supporting own passer
    add_g3_lin(37, 8.0, 18.0)    # Rook attacking enemy passer
    add_g3_lin(38, 6.0, 3.0)     # Queen on semi-open file

    cur = 0

    def alloc_glu(mg=0.0, eg=0.0, sc=0.0):
        nonlocal cur
        u = cur
        cur += 1
        assert cur <= H4_DIM, f"H4_DIM overflow: {cur}"
        W4_out[0, u] = mg
        W4_out[1, u] = eg
        W4_out[2, u] = sc
        return u

    # 1. QUADRATIC KING SAFETY + CAPPED SAFE-CHECK GLU
    def set_king_danger_vec(row_arr, bias_arr, idx, victim_is_black, bias_shift=0.0):
        att = 1 - victim_is_black
        kbase = U_KB_BASE if victim_is_black else U_KW_BASE
        att_q = U_WQ if att == 0 else U_BQ
        SCALE = 1.0 / 1950.0

        row_arr[idx, ug3(12, att)] = 120.0 * SCALE
        row_arr[idx, ug3(13, att)] = 95.0 * SCALE
        row_arr[idx, ug3(14, att)] = 95.0 * SCALE
        row_arr[idx, ug3(15, att)] = 85.0 * SCALE
        row_arr[idx, ug3(16, att)] = 175.0 * SCALE
        row_arr[idx, ug3(17, att)] = 280.0 * SCALE
        row_arr[idx, ug3(18, att)] = 210.0 * SCALE
        row_arr[idx, ug3(19, att)] = 260.0 * SCALE
        row_arr[idx, ug3(20, att)] = 200.0 * SCALE
        row_arr[idx, ug3(21, att)] = 540.0 * SCALE
        row_arr[idx, ug3(22, att)] = 400.0 * SCALE
        row_arr[idx, kbase + 1] = 320.0 * SCALE
        row_arr[idx, kbase + 2] = 210.0 * SCALE
        row_arr[idx, kbase + 4] = 150.0 * SCALE
        row_arr[idx, kbase + 5] = 170.0 * SCALE
        row_arr[idx, kbase + 6] = 95.0 * SCALE   # missing shelter pawn on king flank file -1
        row_arr[idx, kbase + 7] = 145.0 * SCALE  # missing shelter pawn on king center file 0
        row_arr[idx, kbase + 8] = 95.0 * SCALE   # missing shelter pawn on king flank file +1
        row_arr[idx, kbase + 9] = 210.0 * SCALE
        row_arr[idx, kbase + 10] = 270.0 * SCALE
        row_arr[idx, kbase + 11] = 210.0 * SCALE
        row_arr[idx, ug3(23, victim_is_black)] = -30.0 * SCALE
        row_arr[idx, att_q] = 580.0 * SCALE
        bias_arr[idx] = -860.0 * SCALE + bias_shift

    for victim_is_black, sign in ((0, -1.0), (1, 1.0)):
        att = 1 - victim_is_black
        att_q = U_WQ if att == 0 else U_BQ
        att_npm = U_WNPM if att == 0 else U_BNPM
        kbase = U_KB_BASE if victim_is_black else U_KW_BASE

        u = alloc_glu(mg=sign * 420.0, eg=sign * 40.0)
        set_king_danger_vec(W4a, b4a, u, victim_is_black, bias_shift=0.0)
        set_king_danger_vec(W4b, b4b, u, victim_is_black, bias_shift=0.0)

        u = alloc_glu(mg=sign * 320.0, eg=sign * 32.0)
        set_king_danger_vec(W4a, b4a, u, victim_is_black, bias_shift=-0.32)
        set_king_danger_vec(W4b, b4b, u, victim_is_black, bias_shift=-0.32)

        u = alloc_glu(mg=sign * 110.0, eg=sign * 12.0)
        set_king_danger_vec(W4a, b4a, u, victim_is_black, bias_shift=0.0)
        W4b[u, att_q] = 1.0
        W4b[u, att_npm] = 1.0 / 16.0
        b4b[u] = -1.25

        u = alloc_glu(mg=sign * 58.0, eg=sign * 10.0)
        W4a[u, kbase + 3] = 1.0
        W4b[u, kbase + 2] = 1.0

        u = alloc_glu(mg=sign * 38.0, eg=sign * 6.0)
        W4a[u, ug3(17, att)] = 1.0
        W4a[u, ug3(18, att)] = 0.8
        W4a[u, ug3(19, att)] = 1.0
        W4a[u, ug3(20, att)] = 0.9
        W4b[u, att_q] = 0.6
        W4b[u, att_npm] = 1.0 / 24.0
        b4b[u] = -0.25

    # -------------------------------------------------------------------------
    # 2. MATERIAL IMBALANCES (Units 8..21)
    # -------------------------------------------------------------------------
    # Bishop Pair (MG +36, EG +56)
    for is_b, b_u, sign in ((0, U_WB, 1.0), (1, U_BB, -1.0)):
        u = alloc_glu(mg=sign * 36.0, eg=sign * 56.0)
        W4a[u, b_u] = 1.0
        b4a[u] = -1.0   # clip(WB - 1) = 1 iff >= 2 bishops!
        b4b[u] = 1.0

    # Bishop Pair Bonus in Open Positions (fewer total pawns -> +24 EG extra!)
    for is_b, b_u, sign in ((0, U_WB, 1.0), (1, U_BB, -1.0)):
        u = alloc_glu(mg=sign * 10.0, eg=sign * 24.0)
        W4a[u, b_u] = 1.0
        b4a[u] = -1.0
        W4b[u, U_WP] = -1.0 / 16.0
        W4b[u, U_BP] = -1.0 / 16.0
        b4b[u] = 1.0

    # Knights love closed positions (many pawns: up to +24 MG / +20 EG for 2 knights w/ 16 pawns)
    for n_u, sign in ((U_WN, 1.0), (U_BN, -1.0)):
        u = alloc_glu(mg=sign * 26.0, eg=sign * 20.0)
        W4a[u, n_u] = 0.5
        W4b[u, U_WP] = 1.0 / 14.0
        W4b[u, U_BP] = 1.0 / 14.0
        b4b[u] = -0.15

    # Rooks love open positions (few pawns: up to +26 MG / +32 EG for 2 rooks w/ few pawns)
    for r_u, sign in ((U_WR, 1.0), (U_BR, -1.0)):
        u = alloc_glu(mg=sign * 26.0, eg=sign * 32.0)
        W4a[u, r_u] = 0.5
        W4b[u, U_WP] = -1.0 / 14.0
        W4b[u, U_BP] = -1.0 / 14.0
        b4b[u] = 1.0

    # Redundant Rook Pair / Knight Pair small penalty (piece-pair imbalance)
    for r_u, sign in ((U_WR, -1.0), (U_BR, 1.0)):
        u = alloc_glu(mg=sign * 14.0, eg=sign * 8.0)
        W4a[u, r_u] = 1.0
        b4a[u] = -1.0
        b4b[u] = 1.0
    for n_u, sign in ((U_WN, -1.0), (U_BN, 1.0)):
        u = alloc_glu(mg=sign * 10.0, eg=sign * 10.0)
        W4a[u, n_u] = 1.0
        b4a[u] = -1.0
        b4b[u] = 1.0

    # Two Rooks vs Queen bonus (when one side has 2R + no Q vs enemy Q + <=1R)
    for is_b, my_r, my_q, en_q, sign in ((0, U_WR, U_WQ, U_BQ, 1.0), (1, U_BR, U_BQ, U_WQ, -1.0)):
        u = alloc_glu(mg=sign * 22.0, eg=sign * 36.0)
        W4a[u, my_r] = 1.0
        W4a[u, my_q] = -2.0
        b4a[u] = -1.0  # >=2 own rooks and 0 own queens
        W4b[u, en_q] = 1.0

    # -------------------------------------------------------------------------
    # 3. STRATEGIC SYNERGIES (Units 22..35)
    # -------------------------------------------------------------------------
    # Space * Piece Count (only matters when own non-pawn material >= 10)
    for is_b, npm_u, sign in ((0, U_WNPM, 1.0), (1, U_BNPM, -1.0)):
        u = alloc_glu(mg=sign * 42.0, eg=0.0)
        W4a[u, ug3(35, is_b)] = 1.0 / 10.0
        W4b[u, npm_u] = 1.0 / 20.0
        b4b[u] = -0.30

    # Outside Passed Pawn (passer on wing A-B while enemy has 0 pawns on A-C, etc.)
    for is_b, pass_qs, en_qs, pass_ks, en_ks, sign in (
        (0, U_W_QSPASS, U_B_QSP, U_W_KSPASS, U_B_KSP, 1.0),
        (1, U_B_QSPASS, U_W_QSP, U_B_KSPASS, U_W_KSP, -1.0),
    ):
        u = alloc_glu(mg=sign * 10.0, eg=sign * 38.0)
        W4a[u, pass_qs] = 1.0
        W4b[u, en_qs] = -4.0
        b4b[u] = 1.0

        u = alloc_glu(mg=sign * 10.0, eg=sign * 38.0)
        W4a[u, pass_ks] = 1.0
        W4b[u, en_ks] = -4.0
        b4b[u] = 1.0

    # Endgame Mop-Up (when leading by >= 4 non-pawn material and opponent has <= 4 npm)
    for is_b, my_npm, en_npm, kbase, sign in (
        (0, U_WNPM, U_BNPM, U_KW_BASE, 1.0),
        (1, U_BNPM, U_WNPM, U_KB_BASE, -1.0),
    ):
        u = alloc_glu(mg=0.0, eg=sign * 145.0)
        W4a[u, kbase + 0] = 1.0  # k_mopup [0, 1]
        W4b[u, my_npm] = 0.25
        W4b[u, en_npm] = -0.50
        b4b[u] = -0.75  # fires strongly when my_npm - 2*en_npm >= 4 (e.g. KR vs K, KQ vs K, KBB vs K)

    # Rook on 7th Rank Extra Synergy with Enemy Pawns on 7th or Trapped Enemy King on 8th
    for is_b, r7_ch, en_p, sign in ((0, 30, U_BP, 1.0), (1, 30, U_WP, -1.0)):
        u = alloc_glu(mg=sign * 18.0, eg=sign * 26.0)
        W4a[u, ug3(r7_ch, is_b)] = 1.0
        W4b[u, en_p] = 0.25

    # Double-Rook Battery on Open File / 7th Rank Bonus
    for is_b, sign in ((0, 1.0), (1, -1.0)):
        u = alloc_glu(mg=sign * 16.0, eg=sign * 14.0)
        W4a[u, ug3(29, is_b)] = 1.0  # rook battery
        W4b[u, ug3(28, is_b)] = 0.5  # open file

    # STM-Gated Immediate Hanging and Pawn-Threat Bonuses
    for is_b, sign in ((0, 1.0), (1, -1.0)):
        u = alloc_glu(mg=sign * 28.0, eg=sign * 20.0)
        W4a[u, ug3(0, is_b)] = 1.0
        if is_b == 0:
            W4b[u, U_STM] = 1.0
        else:
            W4b[u, U_STM] = -1.0
            b4b[u] = 1.0

        u = alloc_glu(mg=sign * 24.0, eg=sign * 16.0)
        W4a[u, ug3(1, is_b)] = 1.0
        W4a[u, ug3(2, is_b)] = 1.0
        W4a[u, ug3(3, is_b)] = 1.0
        if is_b == 0:
            W4b[u, U_STM] = 1.0
        else:
            W4b[u, U_STM] = -1.0
            b4b[u] = 1.0

    # TRUE Double-Hanging (>= 2 hanging pieces) and TRUE Pawn Fork (>= 2 pieces attacked by pawns)
    for is_b, sign in ((0, 1.0), (1, -1.0)):
        u = alloc_glu(mg=sign * 36.0, eg=sign * 24.0)
        W4a[u, ug3(0, is_b)] = 1.0
        b4a[u] = -1.0
        b4b[u] = 1.0

        u = alloc_glu(mg=sign * 48.0, eg=sign * 32.0)
        W4a[u, ug3(1, is_b)] = 1.0
        W4a[u, ug3(2, is_b)] = 1.0
        W4a[u, ug3(3, is_b)] = 1.0
        b4a[u] = -1.0
        b4b[u] = 1.0

    # EXACT Rule of the Square (ONLY when defending side has my_npm == 0!)
    for unstop_u, my_npm, sign in (
        (U_KW_UNSTOP, U_WNPM, -1.0),
        (U_KB_UNSTOP, U_BNPM, 1.0),
    ):
        u = alloc_glu(mg=0.0, eg=sign * 185.0)
        W4a[u, unstop_u] = 1.0
        W4b[u, my_npm] = -1.0
        b4b[u] = 1.0

    # -------------------------------------------------------------------------
    # 4. ENDGAME SCALING AND DRAWISHNESS GATE (BUG-FREE!)
    # -------------------------------------------------------------------------
    # (a) Insufficient Material: 0 pawns and both npm <= 3 -> scale = 0.0
    u = alloc_glu(sc=-1.0)
    W4a[u, U_WP] = -5.0
    W4a[u, U_BP] = -5.0
    W4a[u, U_WNPM] = -1.0
    b4a[u] = 4.0
    W4b[u, U_WP] = -5.0
    W4b[u, U_BP] = -5.0
    W4b[u, U_BNPM] = -1.0
    b4b[u] = 4.0

    # (b) KNN vs K -> scale = 0.0
    for my_n, my_b, my_r, my_q, en_npm in (
        (U_WN, U_WB, U_WR, U_WQ, U_BNPM),
        (U_BN, U_BB, U_BR, U_BQ, U_WNPM),
    ):
        u = alloc_glu(sc=-1.0)
        W4a[u, U_WP] = -5.0
        W4a[u, U_BP] = -5.0
        W4a[u, my_b] = -5.0
        W4a[u, my_r] = -5.0
        W4a[u, my_q] = -5.0
        W4a[u, my_n] = -1.0
        b4a[u] = 3.0
        W4b[u, en_npm] = -1.0
        b4b[u] = 1.0

    # (c) Pure OCB (-0.32) + OCB low phase (-0.16) -> total -0.48 (scale 0.52) for pure OCB
    for wl, bd in ((U_WBL, U_BBD), (U_WBD, U_BBL)):
        u = alloc_glu(sc=-0.32)
        W4a[u, wl] = 1.0
        W4a[u, bd] = 1.0
        W4a[u, U_WB] = -0.5
        W4a[u, U_BB] = -0.5
        b4a[u] = 0.0
        for p_u in (U_WN, U_WR, U_WQ, U_BN, U_BR, U_BQ):
            W4b[u, p_u] = -1.0
        b4b[u] = 1.0

    for wl, bd in ((U_WBL, U_BBD), (U_WBD, U_BBL)):
        u = alloc_glu(sc=-0.16)
        W4a[u, wl] = 1.0
        W4a[u, bd] = 1.0
        W4a[u, U_WB] = -0.5
        W4a[u, U_BB] = -0.5
        b4a[u] = 0.0
        W4b[u, U_PHASE] = -1.0 / 8.0
        b4b[u] = 1.25

    # (d) Zero pawns both sides with |W_npm - B_npm| <= 3 -> scale -= 0.25
    u = alloc_glu(sc=-0.25)
    W4a[u, U_WP] = -8.0
    W4a[u, U_BP] = -8.0
    W4a[u, U_WNPM] = -1.0
    W4a[u, U_BNPM] = 1.0
    b4a[u] = 4.0
    W4b[u, U_WP] = -8.0
    W4b[u, U_BP] = -8.0
    W4b[u, U_BNPM] = -1.0
    W4b[u, U_WNPM] = 1.0
    b4b[u] = 4.0

    # (e) Zero pawns for White while White leads slightly (2 <= W_npm - B_npm <= 3) -> scale -= 0.40
    # NEVER fires when W_npm <= B_npm!
    u = alloc_glu(sc=-0.40)
    W4a[u, U_WP] = -8.0
    W4a[u, U_WNPM] = 1.0
    W4a[u, U_BNPM] = -1.0
    b4a[u] = -0.5
    W4b[u, U_WP] = -8.0
    W4b[u, U_WNPM] = -1.0
    W4b[u, U_BNPM] = 1.0
    b4b[u] = 4.0

    # (f) Zero pawns for Black while Black leads slightly (2 <= B_npm - W_npm <= 3) -> scale -= 0.40
    u = alloc_glu(sc=-0.40)
    W4a[u, U_BP] = -8.0
    W4a[u, U_BNPM] = 1.0
    W4a[u, U_WNPM] = -1.0
    b4a[u] = -0.5
    W4b[u, U_BP] = -8.0
    W4b[u, U_BNPM] = -1.0
    W4b[u, U_WNPM] = 1.0
    b4b[u] = 4.0

    # (g) Pure R vs R endgame with <= 1 pawn total -> scale -= 0.22
    u = alloc_glu(sc=-0.22)
    W4a[u, U_WP] = -0.5
    W4a[u, U_BP] = -0.5
    b4a[u] = 1.5
    for p_u in (U_WN, U_WB, U_WQ, U_BN, U_BB, U_BQ):
        W4b[u, p_u] = -1.0
    W4b[u, U_WR] = 0.5
    W4b[u, U_BR] = 0.5
    b4b[u] = 0.0

    # (h) 50-Move Rule Smooth Decay
    u = alloc_glu(sc=-0.75)
    W4a[u, U_HM] = 1.0 / 0.60
    b4a[u] = -0.40 / 0.60
    b4b[u] = 1.0

    # (i) Back-Rank Mate Vulnerability
    for is_b, kbase, en_r, en_q, sign in (
        (0, U_KW_BASE, U_BR, U_BQ, -1.0),
        (1, U_KB_BASE, U_WR, U_WQ, 1.0),
    ):
        u = alloc_glu(mg=sign * 16.0, eg=sign * 22.0)
        W4a[u, kbase + 5] = 1.0
        W4b[u, en_r] = 1.0
        W4b[u, en_q] = 1.0

    # (j) Exact Bad Bishop Penalty (single bishop + excess center-weighted own pawns on its color)
    for my_b, oth_b, own_same, own_opp, sign in (
        (U_WBL, U_WBD, U_WPL, U_WPD, -1.0),
        (U_WBD, U_WBL, U_WPD, U_WPL, -1.0),
        (U_BBL, U_BBD, U_BPL, U_BPD,  1.0),
        (U_BBD, U_BBL, U_BPD, U_BPL,  1.0),
    ):
        u = alloc_glu(mg=sign * 24.0, eg=sign * 34.0)
        W4a[u, my_b] = 1.0
        W4a[u, oth_b] = -1.0  # only fires for single-color bishop (no bishop pair)
        W4b[u, own_same] = 1.0 / 8.0
        W4b[u, own_opp] = -1.0 / 8.0
        b4b[u] = -0.10  # slight excess needed before penalizing

    # (k) Good Bishop Targets (excess center-weighted ENEMY pawns on our bishop's square color)
    for my_b, en_same, en_opp, sign in (
        (U_WBL, U_BPL, U_BPD,  1.0),
        (U_WBD, U_BPD, U_BPL,  1.0),
        (U_BBL, U_WPL, U_WPD, -1.0),
        (U_BBD, U_WPD, U_WPL, -1.0),
    ):
        u = alloc_glu(mg=sign * 12.0, eg=sign * 20.0)
        W4a[u, my_b] = 1.0
        W4b[u, en_same] = 1.0 / 8.0
        W4b[u, en_opp] = -1.0 / 8.0
        b4b[u] = -0.10

    # (l) Center-Closedness Synergies (Knights love closed center; Bishops love open center)
    for n_u, sign in ((U_WN, 1.0), (U_BN, -1.0)):
        u = alloc_glu(mg=sign * 14.0, eg=sign * 10.0)
        W4a[u, n_u] = 0.5
        W4b[u, U_CPAWNS] = 1.0 / 4.5
        b4b[u] = -1.5 / 4.5
    for b_u, sign in ((U_WB, 1.0), (U_BB, -1.0)):
        u = alloc_glu(mg=sign * 12.0, eg=sign * 14.0)
        W4a[u, b_u] = 0.5
        W4b[u, U_CPAWNS] = -1.0 / 4.5
        b4b[u] = 5.5 / 4.5

    # (m) Queen + Knight Synergy
    for q_u, n_u, sign in ((U_WQ, U_WN, 1.0), (U_BQ, U_BN, -1.0)):
        u = alloc_glu(mg=sign * 10.0, eg=sign * 12.0)
        W4a[u, q_u] = 1.0
        W4b[u, n_u] = 1.0

    # (n) Two-Wing Endgame Bishop Advantage (fires iff own Bishop >= 1 AND pawns on BOTH QS and KS!)
    for b_u, sign in ((U_WB, 1.0), (U_BB, -1.0)):
        u = alloc_glu(mg=sign * 6.0, eg=sign * 20.0)
        W4a[u, b_u] = 4.0
        W4a[u, U_W_QSP] = 2.0
        W4a[u, U_B_QSP] = 2.0
        b4a[u] = -4.0  # ==0 when b_u==0 (since max 2*(1+1)-4=0); clip(2*(W_QSP+B_QSP)) when b_u>=1!
        W4b[u, U_W_KSP] = 2.0
        W4b[u, U_B_KSP] = 2.0

    assert cur <= H4_DIM, f"H4_DIM overflow: {cur}"
    return W_out_lin, b_out_lin, W4a, b4a, W4b, b4b, W4_out, b4_out


# =============================================================================
# Textbook Reference Forward Pass (100% Pure Tensor Ops Over Raw Inputs)
# =============================================================================
PIECE_MAP = {
    'P': WP, 'N': WN, 'B': WB, 'R': WR, 'Q': WQ, 'K': WK,
    'p': BP, 'n': BN, 'b': BB, 'r': BR, 'q': BQ, 'k': BK,
}


def parse_fen(fen):
    parts = fen.strip().split()
    board_str = parts[0]
    stm = 0 if parts[1] == 'w' else 1
    cast = parts[2] if len(parts) > 2 else '-'
    hm = int(parts[4]) if len(parts) > 4 else 0
    hm = max(0, min(100, hm))

    x = np.zeros((IN_DIM,), dtype=np.int32)
    wk_sq = 4
    bk_sq = 60
    r = 7
    f = 0
    for ch in board_str:
        if ch == '/':
            r -= 1
            f = 0
        elif ch.isdigit():
            f += int(ch)
        else:
            p = PIECE_MAP[ch]
            sq = r * 8 + f
            x[p * 64 + sq] = 1
            if p == WK:
                wk_sq = sq
            elif p == BK:
                bk_sq = sq
            f += 1

    x_fen = np.array([
        1.0 if stm == 0 else 0.0,
        1.0 if 'K' in cast else 0.0,
        1.0 if 'Q' in cast else 0.0,
        1.0 if 'k' in cast else 0.0,
        1.0 if 'q' in cast else 0.0,
        hm / 100.0,
    ], dtype=np.float32)
    return x, x_fen, stm, wk_sq, bk_sq


def mirror_fen(fen):
    parts = fen.strip().split()
    ranks = parts[0].split('/')[::-1]
    mranks = []
    for rk in ranks:
        mranks.append("".join(c.lower() if c.isupper() else c.upper() for c in rk))
    stm = 'b' if parts[1] == 'w' else 'w'
    cast = parts[2] if len(parts) > 2 else '-'
    if cast != '-':
        nc = ""
        if 'k' in cast: nc += 'K'
        if 'q' in cast: nc += 'Q'
        if 'K' in cast: nc += 'k'
        if 'Q' in cast: nc += 'q'
        cast = nc if nc else '-'
    ep = parts[3] if len(parts) > 3 else '-'
    hm = parts[4] if len(parts) > 4 else '0'
    fm = parts[5] if len(parts) > 5 else '1'
    return f"{'/'.join(mranks)} {stm} {cast} {ep} {hm} {fm}"


def eval_fen_ref(fen, T):
    """Pure tensor forward pass — bit-exact specification matched by engine.cpp."""
    x, x_fen, stm, wk_sq, bk_sq = parse_fen(fen)

    # Layer 1A: Linear Skip
    h1_lin = T["b_lin"].astype(np.int32) + x @ T["W_lin"].astype(np.int32)

    # Layer 1B: Exact Ray-Clear
    h1_ray = np.clip(T["b1_ray"].astype(np.int32) + x @ T["W1_ray"].astype(np.int32), 0, 1)

    # Layer 1C: Pawn Spatial + Pawn Structure
    h1_psq = np.clip(T["b1_psq"].astype(np.int32) + x @ T["W1_psq"].astype(np.int32), 0, 1).reshape(C_PSQ, 64)
    h1_pstruct = np.clip(T["b1_pstruct"].astype(np.int32) + x @ T["W1_pstruct"].astype(np.int32), 0, QA_PAWN)
    pstruct_out = h1_pstruct @ T["W_pstruct_out"].astype(np.int32)  # [10], scaled by QA_PAWN

    # Layer 1D: HalfKAv2_hm King Perspective (White & Black mirrored)
    flip_w = 7 if (wk_sq & 7) < 4 else 0
    kb_w = (wk_sq >> 3) * 4 + (((wk_sq ^ flip_w) & 7) - 4)
    rel_b = bk_sq ^ 56
    flip_b = 7 if (rel_b & 7) < 4 else 0
    kb_b = (rel_b >> 3) * 4 + (((rel_b ^ flip_b) & 7) - 4)

    xw = np.zeros((IN_DIM,), dtype=np.int32)
    xb = np.zeros((IN_DIM,), dtype=np.int32)
    active_feats = np.nonzero(x)[0]
    for f in active_feats:
        p = int(f // 64)
        sq = int(f % 64)
        xw[p * 64 + (sq ^ flip_w)] = 1
        p_flip = (p + 6) if p < 6 else (p - 6)
        xb[p_flip * 64 + ((sq ^ 56) ^ flip_b)] = 1

    h1_kw = np.clip(T["b1_k"][kb_w].astype(np.int32) + xw @ T["W1_k"][kb_w].astype(np.int32), 0, QA_K)
    h1_kb = np.clip(T["b1_k"][kb_b].astype(np.int32) + xb @ T["W1_k"][kb_b].astype(np.int32), 0, QA_K)
    kw_out = h1_kw @ T["W_k_out"].astype(np.int32)
    kb_out = h1_kb @ T["W_k_out"].astype(np.int32)
    k_mg = float(kw_out[0] - kb_out[0]) / float(QA_K)
    k_eg = float(kw_out[1] - kb_out[1]) / float(QA_K)

    # Pre-L2 Safe Squares (1x1 Conv over raw x[0..11] + h1_psq[0..15])
    Z_pre = np.vstack([x.reshape(12, 64), h1_psq])  # [28, 64]
    safe_planes = np.clip(T["b_safe"][:, None].astype(np.int32) + T["W_safe"].astype(np.int32) @ Z_pre, 0, 1)

    # Layer 2: Sparse Bilinear Ray-Attention + Concave Mobility MLP
    l2_ptr = T["l2_ptr"]
    l2_dst = T["l2_dst"]
    l2_plane = T["l2_plane"]
    l2_ray = T["l2_ray"]
    l2_mflag = T["l2_mflag"]
    l2_cnt_group = T["l2_cnt_group"]
    l2_mob_slot = T["l2_mob_slot"]
    l2_mob_safe_ch = T["l2_mob_safe_ch"]

    h2_sq = np.zeros((C_L2_PLANES, 64), dtype=np.int32)
    # Count attacks per color starting from pawn attack counts (att_P + att2_P)
    w_cnt = h1_psq[0].copy() + h1_psq[2].copy()
    b_cnt = h1_psq[1].copy() + h1_psq[3].copy()

    mob_mg = np.float32(0.0)
    mob_eg = np.float32(0.0)

    for f in active_feats:
        st, en = int(l2_ptr[f]), int(l2_ptr[f + 1])
        sl = int(l2_mob_slot[f])
        safe_ch = int(l2_mob_safe_ch[sl]) if sl >= 0 else 0
        m_cnt = 0
        for e in range(st, en):
            r_id = int(l2_ray[e])
            hit = 1 if r_id == 0 else int(h1_ray[r_id - 1])
            if hit:
                dst = int(l2_dst[e])
                pl = int(l2_plane[e])
                h2_sq[pl, dst] = 1
                grp = int(l2_cnt_group[pl])
                if grp == 0:
                    w_cnt[dst] += 1
                elif grp == 1:
                    b_cnt[dst] += 1
                if l2_mflag[e] and safe_planes[safe_ch, dst]:
                    m_cnt += 1
        if sl >= 0:
            mf = np.float32(m_cnt)
            h_m = np.clip(T["W_mob_1"][sl] * mf + T["b_mob_1"][sl], np.float32(0.0), np.float32(1.0))
            mob_mg = np.float32(mob_mg + T["b_mob_mg"][sl] + np.dot(T["W_mob_mg"][sl], h_m))
            mob_eg = np.float32(mob_eg + T["b_mob_eg"][sl] + np.dot(T["W_mob_eg"][sl], h_m))

    att_w_any = np.clip(w_cnt, 0, 1)
    att_w_by2 = np.clip(w_cnt - 1, 0, 1)
    att_b_any = np.clip(b_cnt, 0, 1)
    att_b_by2 = np.clip(b_cnt - 1, 0, 1)

    # Layer 3: Two-Stage Spatial 1x1 Conv + Global Sum-Pooling
    Z_base = np.vstack([
        x.reshape(12, 64),
        h1_psq,
        h2_sq,
        att_w_any[None, :], att_w_by2[None, :],
        att_b_any[None, :], att_b_by2[None, :],
        T["Z_const"].astype(np.int32),
    ])  # [54, 64]
    Z_der = np.clip(T["b3a"][:, None].astype(np.int32) + T["W3a"].astype(np.int32) @ Z_base, 0, 1)
    Z_all = np.vstack([Z_base, Z_der])  # [72, 64]
    h3_sq = np.clip(T["b3b"][:, None].astype(np.int32) + T["W3b"].astype(np.int32) @ Z_all, 0, 1)
    g3 = h3_sq.sum(axis=1).astype(np.float32)  # [80]

    # Layer 4: Assemble u[162] -> Linear Skip + 96-Unit Uniform GLU -> Tapered Output * Scale
    u = np.zeros((U_DIM,), dtype=np.float32)
    u[0:24] = h1_lin.astype(np.float32) / np.float32(QA_LIN)
    u[24:34] = pstruct_out.astype(np.float32) / np.float32(QA_PAWN)
    u[34:46] = h1_kw[2:14].astype(np.float32) / np.float32(QA_K)
    u[46] = np.float32(kw_out[2]) / np.float32(QA_K)
    u[47:59] = h1_kb[2:14].astype(np.float32) / np.float32(QA_K)
    u[59] = np.float32(kb_out[2]) / np.float32(QA_K)
    u[60:152] = g3
    u[152:158] = x_fen
    u[158] = mob_mg
    u[159] = mob_eg
    u[160] = np.float32(k_mg)
    u[161] = np.float32(k_eg)

    mg = np.float32(T["b_out_lin"][0] + np.dot(T["W_out_lin"][0], u))
    eg = np.float32(T["b_out_lin"][1] + np.dot(T["W_out_lin"][1], u))

    a4 = np.clip(T["b4a"] + T["W4a"] @ u, np.float32(0.0), np.float32(1.0))
    b4 = np.clip(T["b4b"] + T["W4b"] @ u, np.float32(0.0), np.float32(1.0))
    h4 = a4 * b4

    mg = np.float32(mg + T["b4_out"][0] + np.dot(T["W4_out"][0], h4))
    eg = np.float32(eg + T["b4_out"][1] + np.dot(T["W4_out"][1], h4))
    scale = np.float32(np.clip(T["b4_out"][2] + np.dot(T["W4_out"][2], h4), np.float32(0.0), np.float32(1.0)))

    phase = np.float32(np.clip(u[U_PHASE] / np.float32(24.0), np.float32(0.0), np.float32(1.0)))
    score_w = int(math.floor(float((phase * mg + (np.float32(1.0) - phase) * eg) * scale) + 0.5))
    return score_w if stm == 0 else -score_w


def main():
    W_lin, b_lin = build_w_lin()
    W1_ray, b1_ray, pair_to_idx = build_w1_ray()
    W1_psq, b1_psq, W1_pstruct, b1_pstruct, W_pstruct_out = build_w1_pawn()
    W1_k, b1_k, W_k_out = build_w1_k()
    (l2_ptr, l2_dst, l2_plane, l2_ray, l2_mflag, l2_cnt_group,
     l2_mob_slot, l2_mob_safe_ch,
     W_mob_1, b_mob_1, W_mob_mg, b_mob_mg, W_mob_eg, b_mob_eg) = build_layer2(pair_to_idx)
    Z_const, W_safe, b_safe, W3a, b3a, W3b, b3b = build_layer3()
    W_out_lin, b_out_lin, W4a, b4a, W4b, b4b, W4_out, b4_out = build_layer4()

    tensors = dict(
        W_lin=W_lin, b_lin=b_lin,
        W1_ray=W1_ray, b1_ray=b1_ray,
        W1_psq=W1_psq, b1_psq=b1_psq,
        W1_pstruct=W1_pstruct, b1_pstruct=b1_pstruct, W_pstruct_out=W_pstruct_out,
        W1_k=W1_k, b1_k=b1_k, W_k_out=W_k_out,
        l2_ptr=l2_ptr, l2_dst=l2_dst, l2_plane=l2_plane, l2_ray=l2_ray, l2_mflag=l2_mflag,
        l2_cnt_group=l2_cnt_group, l2_mob_slot=l2_mob_slot, l2_mob_safe_ch=l2_mob_safe_ch,
        W_mob_1=W_mob_1, b_mob_1=b_mob_1, W_mob_mg=W_mob_mg, b_mob_mg=b_mob_mg,
        W_mob_eg=W_mob_eg, b_mob_eg=b_mob_eg,
        Z_const=Z_const, W_safe=W_safe, b_safe=b_safe,
        W3a=W3a, b3a=b3a, W3b=W3b, b3b=b3b,
        W_out_lin=W_out_lin, b_out_lin=b_out_lin,
        W4a=W4a, b4a=b4a, W4b=W4b, b4b=b4b, W4_out=W4_out, b4_out=b4_out,
    )

    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "weights.npz")
    np.savez_compressed(out_path, **tensors)

    total_params = sum(int(v.size) for v in tensors.values())
    fsize = os.path.getsize(out_path)
    print(f"Saved PureNetV21 (RayNet v2) to {out_path} ({fsize:,} bytes compressed)")
    print(f"Total parameters: {total_params:,}")
    print(f"Layer 2 bilinear edges: {len(l2_dst):,}")

    # Sanity & exact color symmetry checks!
    TESTS = [
        ("startpos",           "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"),
        ("kiwipete",           "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"),
        ("trapped_rook",       "4k3/pppppppp/8/8/8/8/PPPPPPPP/R3K3 w - - 0 1"),
        ("open_rook",          "4k3/pppp1ppp/8/8/8/8/PPPP1PPP/4R1K1 w - - 0 1"),
        ("blocked_bishop",     "4k3/pppppppp/8/8/8/1P1P4/P1P1PPPP/2B1K3 w - - 0 1"),
        ("open_bishop",        "4k3/pppppppp/8/8/4B3/8/PPPPPPPP/4K3 w - - 0 1"),
        ("hanging_queen",      "4k3/pppp1ppp/8/8/4q3/8/PPPP1PPP/4R1K1 w - - 0 1"),
        ("king_attack_storm",  "r4rk1/pp2pp1p/2p3p1/3p3Q/3P2N1/2PB4/PP3PPP/R4RK1 w - - 0 1"),
        ("safe_q_check",       "r3k2r/ppp2ppp/8/4Q3/8/8/PPP2PPP/R3K2R w KQkq - 0 1"),
        ("passer_free_6th",    "4k3/8/4P3/8/8/8/8/4K3 w - - 0 1"),
        ("passer_blocked_6th", "4k3/4n3/4P3/8/8/8/8/4K3 w - - 0 1"),
        ("ocb_endgame",        "4k3/pp3ppp/8/8/3b4/8/PP1PPPPP/3BK3 w - - 0 1"),
        ("k_vs_k",             "4k3/8/8/8/8/8/8/4K3 w - - 0 1"),
        ("kn_vs_k",            "4k3/8/8/8/8/8/8/4K1N1 w - - 0 1"),
        ("knn_vs_k",           "4k3/8/8/8/8/8/8/3NKN2 w - - 0 1"),
        ("kr_vs_k_corner",     "7k/8/5K2/8/8/8/8/R7 w - - 0 1"),
        ("kr_vs_k_center",     "8/8/8/3k4/8/8/8/R3K3 w - - 0 1"),
        ("bishop_pair_open",   "4k3/ppp2ppp/8/8/2B1B3/8/PPP2PPP/4K3 w - - 0 1"),
        ("knight_outpost",     "r3k2r/pp3ppp/2p5/3N4/4P3/8/PPP2PPP/R3K2R w KQkq - 0 1"),
        ("pawn_eg_unstop",     "4k3/8/8/8/p7/8/8/6K1 w - - 0 1"),
        ("kb_vs_kbpp_winning", "4k3/pp6/8/8/8/3b4/8/3BK3 b - - 0 1"),
        ("pinned_knight",      "4k3/8/4r3/8/4N3/8/8/4K3 w - - 0 1"),
        ("loss1_12_f3_Qf6",    "rn3rk1/p2n1pbp/2pP1qp1/1p6/4P1b1/2NBBP2/PPPQ2PP/R4RK1 w - - 1 13"),
        ("loss1_10_exd6_Qxh4", "rn2k2r/p2n1pbp/2pP2p1/1p6/4P1bq/2NBB3/PPPQ1PPP/R3K2R w KQkq - 0 11"),
    ]
    print("\n--- Sanity & Symmetry Verification ---")
    max_sym_err = 0
    for name, fen in TESTS:
        s1 = eval_fen_ref(fen, tensors)
        s2 = eval_fen_ref(mirror_fen(fen), tensors)
        # Note: eval_fen_ref returns STM-relative score! So mirror_fen (which flips STM AND colors) MUST equal s1!
        err = abs(s1 - s2)
        max_sym_err = max(max_sym_err, err)
        print(f"  {name:20s}: {s1:+6d} cp  (mirror={s2:+6d}, sym_err={err})")
    assert max_sym_err == 0, f"SYMMETRY ERROR: {max_sym_err}"
    print(f"ALL {len(TESTS)} SANITY & EXACT SYMMETRY CHECKS PASSED (max_sym_err=0)!")


if __name__ == "__main__":
    main()
