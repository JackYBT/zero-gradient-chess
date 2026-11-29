#include <algorithm>
#include <array>
#include <atomic>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <limits>
#include <memory>
#include <sstream>
#include <string>
#include <thread>
#include <utility>
#include <mutex>
#include <condition_variable>
#include <vector>
#if defined(__AVX2__)
#include <immintrin.h>
#elif defined(__SSE2__)
#include <emmintrin.h>
#elif defined(__ARM_NEON)
#include <arm_neon.h>
#endif

#include "purenet_v21.hpp"

namespace chess {

// -----------------------------------------------------------------------------
// Basic Types and Constants
// -----------------------------------------------------------------------------
using U64 = uint64_t;
using Move = uint16_t;

enum Color : int { WHITE = 0, BLACK = 1 };
enum PieceType : int { PAWN = 0, KNIGHT = 1, BISHOP = 2, ROOK = 3, QUEEN = 4, KING = 5, NO_PT = 6 };
enum Piece : int {
    WP = 0, WN = 1, WB = 2, WR = 3, WQ = 4, WK = 5,
    BP = 6, BN = 7, BB = 8, BR = 9, BQ = 10, BK = 11,
    NO_PIECE = 12
};

constexpr int MAX_PLY = 128;
constexpr int ACC_STACK_SIZE = MAX_PLY + 8;
constexpr int MAX_MOVES = 256;
constexpr int INF_SCORE = 31000;
constexpr int MATE_SCORE = 30000;
constexpr int MATE_BOUND = 29000;
constexpr int16_t EVAL_NONE = -32000;
constexpr Move MOVE_NONE = 0;

constexpr U64 FILE_A = 0x0101010101010101ULL;
constexpr U64 FILE_H = 0x8080808080808080ULL;
constexpr U64 NOT_FILE_A = ~FILE_A;
constexpr U64 NOT_FILE_H = ~FILE_H;
constexpr U64 RANK_2 = 0x000000000000FF00ULL;
constexpr U64 RANK_3 = 0x0000000000FF0000ULL;
constexpr U64 RANK_6 = 0x0000FF0000000000ULL;
constexpr U64 RANK_7 = 0x00FF000000000000ULL;

enum MoveFlag : uint32_t {
    MF_QUIET = 0,
    MF_DOUBLE_PUSH = 1,
    MF_CASTLE_K = 2,
    MF_CASTLE_Q = 3,
    MF_CAPTURE = 4,
    MF_EP = 5,
    MF_PROMO_N = 8,
    MF_PROMO_B = 9,
    MF_PROMO_R = 10,
    MF_PROMO_Q = 11,
    MF_PROMO_CAP_N = 12,
    MF_PROMO_CAP_B = 13,
    MF_PROMO_CAP_R = 14,
    MF_PROMO_CAP_Q = 15
};

inline Move encode_move(int from, int to, uint32_t flags) {
    return static_cast<Move>((from & 63) | ((to & 63) << 6) | ((flags & 15) << 12));
}
inline int move_from(Move m) { return m & 63; }
inline int move_to(Move m) { return (m >> 6) & 63; }
inline uint32_t move_flags(Move m) { return (m >> 12) & 15; }
inline bool is_capture(Move m) { return (move_flags(m) & 4U) != 0; }
inline bool is_promo(Move m) { return (move_flags(m) & 8U) != 0; }
inline int promo_piece_type(Move m) { return static_cast<int>((move_flags(m) & 3U) + KNIGHT); }

inline int piece_color(int p) { return p >= 6 ? BLACK : WHITE; }
inline int piece_type(int p) { return p >= 6 ? p - 6 : p; }
inline int make_piece(int c, int pt) { return c * 6 + pt; }

inline int lsb(U64 b) { return __builtin_ctzll(b); }
inline int pop_lsb(U64& b) {
    int sq = __builtin_ctzll(b);
    b &= b - 1;
    return sq;
}
inline int popcount(U64 b) { return __builtin_popcountll(b); }

// -----------------------------------------------------------------------------
// Attack Tables for Move Generation, Check Detection, and SEE
// -----------------------------------------------------------------------------
struct AttackTables {
    U64 knight[64]{};
    U64 king[64]{};
    U64 pawn_att[2][64]{};

    U64 rank_att[64][64]{};
    U64 file_att[64][64]{};
    U64 diag_att[64][64]{};
    U64 anti_att[64][64]{};

    U64 diag_inner_mask[64]{};
    U64 anti_inner_mask[64]{};
    U64 line_bb[64][64]{};
    U64 between_bb[64][64]{};

    static constexpr U64 A_FILE_INNER = 0x0001010101010100ULL;
    static constexpr U64 A_FILE_MULT  = 0x0002040810204000ULL;
    static constexpr U64 DIAG_MULT    = 0x0101010101010101ULL;

    static U64 sliding_ray(int sq, U64 occ, int dr, int df) {
        U64 att = 0;
        int r = sq / 8 + dr;
        int f = sq % 8 + df;
        while (r >= 0 && r < 8 && f >= 0 && f < 8) {
            int s = r * 8 + f;
            U64 bit = 1ULL << s;
            att |= bit;
            if (occ & bit) break;
            r += dr;
            f += df;
        }
        return att;
    }

    void init() {
        const int kn_dr[8] = {-2, -2, -1, -1, 1, 1, 2, 2};
        const int kn_df[8] = {-1, 1, -2, 2, -2, 2, -1, 1};
        const int ki_dr[8] = {-1, -1, -1, 0, 0, 1, 1, 1};
        const int ki_df[8] = {-1, 0, 1, -1, 1, -1, 0, 1};

        for (int sq = 0; sq < 64; ++sq) {
            int r = sq / 8, f = sq % 8;

            U64 kn = 0, ki = 0;
            for (int i = 0; i < 8; ++i) {
                int nr = r + kn_dr[i], nf = f + kn_df[i];
                if (nr >= 0 && nr < 8 && nf >= 0 && nf < 8) kn |= 1ULL << (nr * 8 + nf);
                int kr = r + ki_dr[i], kf = f + ki_df[i];
                if (kr >= 0 && kr < 8 && kf >= 0 && kf < 8) ki |= 1ULL << (kr * 8 + kf);
            }
            knight[sq] = kn;
            king[sq] = ki;

            U64 wp = 0, bp = 0;
            if (r < 7) {
                if (f > 0) wp |= 1ULL << ((r + 1) * 8 + (f - 1));
                if (f < 7) wp |= 1ULL << ((r + 1) * 8 + (f + 1));
            }
            if (r > 0) {
                if (f > 0) bp |= 1ULL << ((r - 1) * 8 + (f - 1));
                if (f < 7) bp |= 1ULL << ((r - 1) * 8 + (f + 1));
            }
            pawn_att[WHITE][sq] = wp;
            pawn_att[BLACK][sq] = bp;

            U64 dm = 0, am = 0;
            for (int nf = 1; nf <= 6; ++nf) {
                int dr = r + (nf - f);
                if (dr >= 0 && dr < 8) dm |= 1ULL << (dr * 8 + nf);
                int ar = r - (nf - f);
                if (ar >= 0 && ar < 8) am |= 1ULL << (ar * 8 + nf);
            }
            diag_inner_mask[sq] = dm;
            anti_inner_mask[sq] = am;

            for (int idx = 0; idx < 64; ++idx) {
                U64 rocc = static_cast<U64>(idx) << (r * 8 + 1);
                rank_att[sq][idx] = sliding_ray(sq, rocc, 0, 1) | sliding_ray(sq, rocc, 0, -1);

                U64 focc = 0;
                for (int nr = 1; nr <= 6; ++nr) {
                    if (idx & (1 << (nr - 1))) focc |= 1ULL << (nr * 8 + f);
                }
                file_att[sq][idx] = sliding_ray(sq, focc, 1, 0) | sliding_ray(sq, focc, -1, 0);

                U64 docc = 0;
                for (int nf = 1; nf <= 6; ++nf) {
                    int nr = r + (nf - f);
                    if (nr >= 0 && nr < 8 && (idx & (1 << (nf - 1)))) {
                        docc |= 1ULL << (nr * 8 + nf);
                    }
                }
                diag_att[sq][idx] = sliding_ray(sq, docc, 1, 1) | sliding_ray(sq, docc, -1, -1);

                U64 aocc = 0;
                for (int nf = 1; nf <= 6; ++nf) {
                    int nr = r - (nf - f);
                    if (nr >= 0 && nr < 8 && (idx & (1 << (nf - 1)))) {
                        aocc |= 1ULL << (nr * 8 + nf);
                    }
                }
                anti_att[sq][idx] = sliding_ray(sq, aocc, 1, -1) | sliding_ray(sq, aocc, -1, 1);
            }
        }
        for (int s1 = 0; s1 < 64; ++s1) {
            U64 r1 = rook_attacks(s1, 0);
            U64 b1 = bishop_attacks(s1, 0);
            for (int s2 = 0; s2 < 64; ++s2) {
                if (s1 == s2) continue;
                U64 bit1 = 1ULL << s1, bit2 = 1ULL << s2;
                if (r1 & bit2) {
                    line_bb[s1][s2] = (rook_attacks(s1, 0) & rook_attacks(s2, 0)) | bit1 | bit2;
                    between_bb[s1][s2] = rook_attacks(s1, bit2) & rook_attacks(s2, bit1);
                } else if (b1 & bit2) {
                    line_bb[s1][s2] = (bishop_attacks(s1, 0) & bishop_attacks(s2, 0)) | bit1 | bit2;
                    between_bb[s1][s2] = bishop_attacks(s1, bit2) & bishop_attacks(s2, bit1);
                }
            }
        }
    }

    inline U64 rook_attacks(int sq, U64 occ) const {
        int r_idx = static_cast<int>((occ >> ((sq & 56) + 1)) & 63ULL);
        U64 f_bits = (occ >> (sq & 7)) & A_FILE_INNER;
        int f_idx = static_cast<int>((f_bits * A_FILE_MULT) >> 57);
        return rank_att[sq][r_idx] | file_att[sq][f_idx];
    }

    inline U64 bishop_attacks(int sq, U64 occ) const {
        int d_idx = static_cast<int>(((occ & diag_inner_mask[sq]) * DIAG_MULT) >> 57);
        int a_idx = static_cast<int>(((occ & anti_inner_mask[sq]) * DIAG_MULT) >> 57);
        return diag_att[sq][d_idx] | anti_att[sq][a_idx];
    }

    inline U64 queen_attacks(int sq, U64 occ) const {
        return rook_attacks(sq, occ) | bishop_attacks(sq, occ);
    }
};

static AttackTables AT;

// -----------------------------------------------------------------------------
// Zobrist Hashing (Deterministic SplitMix64)
// -----------------------------------------------------------------------------
struct Zobrist {
    U64 psq[12][64]{};
    U64 castling[16]{};
    U64 ep_file[8]{};
    U64 side = 0;

    static U64 splitmix64(U64& x) {
        U64 z = (x += 0x9E3779B97F4A7C15ULL);
        z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
        z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
        return z ^ (z >> 31);
    }

    void init() {
        U64 seed = 0x517CC1B727220A95ULL;
        for (int p = 0; p < 12; ++p)
            for (int sq = 0; sq < 64; ++sq)
                psq[p][sq] = splitmix64(seed);
        for (int c = 0; c < 16; ++c) castling[c] = splitmix64(seed);
        for (int f = 0; f < 8; ++f) ep_file[f] = splitmix64(seed);
        side = splitmix64(seed);
    }
};

static Zobrist ZOB;

// -----------------------------------------------------------------------------
// PureNetV21 (RayNet) — 100% Pure 4-Layer Handwritten Neural Network
// Raw 768 + 6 FEN -> Sparse Incremental L1 (Ray-Clear, Pawn Block, HalfKAv2_hm)
// -> L2 Bilinear Ray-Attention & Concave Mobility -> L3 1x1 Conv -> L4 GLU
// -----------------------------------------------------------------------------

static PureNetV21 NET;

struct UndoInfo {
    int castling = 0;
    int ep_sq = -1;
    int halfmove = 0;
    int8_t captured = NO_PIECE;
    uint8_t wk_sq = 4;
    uint8_t bk_sq = 60;
    uint8_t pushed_acc = 0;
    U64 hash = 0;
};

struct AccDelta {
    uint8_t num_sub = 0;
    uint8_t num_add = 0;
    int8_t sub_p[2]{};
    int8_t sub_sq[2]{};
    int8_t add_p[2]{};
    int8_t add_sq[2]{};
    uint8_t wk_refresh = 0;
    uint8_t bk_refresh = 0;
    int8_t kb_w = 0;
    int8_t flip_w = 0;
    int8_t kb_b = 0;
    int8_t flip_b = 0;
};

static constexpr int CASTLE_MASK[64] = {
    13, 15, 15, 15, 12, 15, 15, 14,
    15, 15, 15, 15, 15, 15, 15, 15,
    15, 15, 15, 15, 15, 15, 15, 15,
    15, 15, 15, 15, 15, 15, 15, 15,
    15, 15, 15, 15, 15, 15, 15, 15,
    15, 15, 15, 15, 15, 15, 15, 15,
    15, 15, 15, 15, 15, 15, 15, 15,
     7, 15, 15, 15,  3, 15, 15, 11
};

struct Board {
    static constexpr int MAX_HIST = 2048;

    U64 bb[12]{};
    U64 occ[2]{};
    U64 occ_all = 0;
    int8_t piece[64]{};
    int stm = WHITE;
    int castling = 0;
    int ep_sq = -1;
    int halfmove = 0;
    U64 hash = 0;
    U64 pawn_hash = 0;
    U64 nonpawn_hash[2]{};
    U64 minor_hash = 0;
    U64 major_hash = 0;

    int wk_sq = 4;
    int bk_sq = 60;
    int kb_w = 0, flip_w = 0;
    int kb_b = 0, flip_b = 0;

    U64 hash_hist[MAX_HIST]{};
    int hist_ply = 0;

    // L1-resident single in-place accumulators (zero-memcpy lazy apply/undo!)
    static constexpr int PAWN_CACHE_SIZE = 4096;
    alignas(32) mutable int32_t acc_lin[PureNetV21::LIN_DIM]{};
    alignas(32) mutable int8_t acc_ray[PureNetV21::N_RAY]{};
    mutable int synced_g_ply = 0;

    alignas(32) mutable int16_t acc_wk[PureNetV21::H_K]{};
    mutable int synced_wk_ply = 0;

    alignas(32) mutable int16_t acc_bk[PureNetV21::H_K]{};
    mutable int synced_bk_ply = 0;

    mutable AccDelta delta_stack[ACC_STACK_SIZE];
    int acc_ply = 0;

    struct alignas(32) FinnyEntry {
        U64 bb[12]{};
        alignas(32) int16_t acc[PureNetV21::H_K]{};
        bool valid = false;
    };
    mutable FinnyEntry finny_w[2][PureNetV21::K_BUCKETS];
    mutable FinnyEntry finny_b[2][PureNetV21::K_BUCKETS];
    mutable PureNetV21::PawnBlockEntry pawn_cache[PAWN_CACHE_SIZE];

    void clear_finny() const {
        for (int i = 0; i < PureNetV21::K_BUCKETS; ++i) {
            finny_w[0][i].valid = false; finny_w[1][i].valid = false;
            finny_b[0][i].valid = false; finny_b[1][i].valid = false;
        }
        for (int i = 0; i < PAWN_CACHE_SIZE; ++i) {
            pawn_cache[i].wp = ~0ULL;
            pawn_cache[i].bp = ~0ULL;
        }
    }

    inline const PureNetV21::PawnBlockEntry& get_pawn_block() const {
        const U64 wp = bb[WP], bp = bb[BP];
        const uint32_t idx = static_cast<uint32_t>(
            ((wp * 0x9E3779B97F4A7C15ULL) ^ (bp * 0xBF58476D1CE4E5B9ULL)) >> 52
        ) & (PAWN_CACHE_SIZE - 1);
        PureNetV21::PawnBlockEntry& pe = pawn_cache[idx];
        if (__builtin_expect(pe.wp != wp || pe.bp != bp, 0)) {
            NET.compute_pawn_block(wp, bp, pe);
        }
        return pe;
    }

    void copy_root_from(const Board& src) {
        std::memcpy(bb, src.bb, sizeof(bb));
        std::memcpy(occ, src.occ, sizeof(occ));
        occ_all = src.occ_all;
        std::memcpy(piece, src.piece, sizeof(piece));
        stm = src.stm;
        castling = src.castling;
        ep_sq = src.ep_sq;
        halfmove = src.halfmove;
        hash = src.hash;
        pawn_hash = src.pawn_hash;
        nonpawn_hash[0] = src.nonpawn_hash[0];
        nonpawn_hash[1] = src.nonpawn_hash[1];
        minor_hash = src.minor_hash;
        major_hash = src.major_hash;
        wk_sq = src.wk_sq;
        bk_sq = src.bk_sq;
        kb_w = src.kb_w;
        flip_w = src.flip_w;
        kb_b = src.kb_b;
        flip_b = src.flip_b;
        hist_ply = src.hist_ply;
        if (hist_ply > 0) {
            std::memcpy(hash_hist, src.hash_hist, static_cast<size_t>(std::min(hist_ply, MAX_HIST)) * sizeof(U64));
        }
        src.ensure_acc_synced();
        std::memcpy(acc_lin, src.acc_lin, sizeof(acc_lin));
        std::memcpy(acc_ray, src.acc_ray, sizeof(acc_ray));
        std::memcpy(acc_wk, src.acc_wk, sizeof(acc_wk));
        std::memcpy(acc_bk, src.acc_bk, sizeof(acc_bk));
        acc_ply = 0;
        synced_g_ply = 0;
        synced_wk_ply = 0;
        synced_bk_ply = 0;
    }

    inline void update_wk_meta(int sq) {
        wk_sq = sq;
        flip_w = (sq & 7) < 4 ? 7 : 0;
        kb_w = ((sq >> 3) * 4) + (((sq ^ flip_w) & 7) - 4);
    }

    inline void update_bk_meta(int sq) {
        bk_sq = sq;
        int rel = sq ^ 56;
        flip_b = (rel & 7) < 4 ? 7 : 0;
        kb_b = ((rel >> 3) * 4) + (((rel ^ flip_b) & 7) - 4);
    }

    template <int SIGN>
    inline void apply_ray_sq(int sq) const {
        const PureNetV21::SparseI8* __restrict nz = NET.sq_ray_nz.data();
        const int en = NET.sq_ray_ptr[sq + 1];
        if constexpr (SIGN > 0) {
            for (int k = NET.sq_ray_ptr[sq]; k < en; ++k) acc_ray[nz[k].row] += nz[k].val;
        } else {
            for (int k = NET.sq_ray_ptr[sq]; k < en; ++k) acc_ray[nz[k].row] -= nz[k].val;
        }
    }

    template <int SIGN>
    inline void apply_ray_feat(int f) const {
        const PureNetV21::SparseI8* __restrict nz = NET.feat_ray_nz.data();
        const int en = NET.feat_ray_ptr[f + 1];
        if constexpr (SIGN > 0) {
            for (int k = NET.feat_ray_ptr[f]; k < en; ++k) acc_ray[nz[k].row] += nz[k].val;
        } else {
            for (int k = NET.feat_ray_ptr[f]; k < en; ++k) acc_ray[nz[k].row] -= nz[k].val;
        }
    }

    template <int SIGN>
    inline void apply_lin_feat(int f) const {
        const int32_t* __restrict wl = NET.W_lin[f];
        if constexpr (SIGN > 0) {
            for (int i = 0; i < PureNetV21::LIN_DIM; ++i) acc_lin[i] += wl[i];
        } else {
            for (int i = 0; i < PureNetV21::LIN_DIM; ++i) acc_lin[i] -= wl[i];
        }
    }

    template <int SIGN>
    inline void apply_g_delta(const AccDelta& d) const {
        for (int i = 0; i < d.num_sub; ++i) apply_lin_feat<-SIGN>(d.sub_p[i] * 64 + d.sub_sq[i]);
        for (int i = 0; i < d.num_add; ++i) apply_lin_feat<+SIGN>(d.add_p[i] * 64 + d.add_sq[i]);

        if (__builtin_expect(!NET.ray_lut_valid, 0)) {
            if (NET.ray_occ_uniform) {
                if (d.num_sub == 2 && d.num_add == 1 && d.sub_sq[0] == d.add_sq[0]) {
                    apply_ray_sq<-SIGN>(d.sub_sq[1]);
                } else if (d.num_sub == 2 && d.num_add == 1 && d.sub_sq[1] == d.add_sq[0]) {
                    apply_ray_sq<-SIGN>(d.sub_sq[0]);
                } else {
                    for (int i = 0; i < d.num_sub; ++i) apply_ray_sq<-SIGN>(d.sub_sq[i]);
                    for (int i = 0; i < d.num_add; ++i) apply_ray_sq<+SIGN>(d.add_sq[i]);
                }
            } else {
                for (int i = 0; i < d.num_sub; ++i) apply_ray_feat<-SIGN>(d.sub_p[i] * 64 + d.sub_sq[i]);
                for (int i = 0; i < d.num_add; ++i) apply_ray_feat<+SIGN>(d.add_p[i] * 64 + d.add_sq[i]);
            }
        }
    }

    inline void apply_g_delta_inplace(const AccDelta& d) const { apply_g_delta<+1>(d); }
    inline void undo_g_delta_inplace(const AccDelta& d) const  { apply_g_delta<-1>(d); }

    template <int SIGN>
    inline void apply_k_feat(int16_t* __restrict acc, int kb, int f) const {
        const int idx = kb * PureNetV21::IN_DIM + f;
        const PureNetV21::SparseI16* __restrict nz = NET.wk_nz.data();
        const int en = NET.wk_col_ptr[idx + 1];
        if constexpr (SIGN > 0) {
            for (int k = NET.wk_col_ptr[idx]; k < en; ++k) acc[nz[k].row] += nz[k].val;
        } else {
            for (int k = NET.wk_col_ptr[idx]; k < en; ++k) acc[nz[k].row] -= nz[k].val;
        }
    }

    template <int SIGN>
    inline void apply_wk_delta(const AccDelta& d) const {
        const int kb = d.kb_w, fl = d.flip_w;
        for (int i = 0; i < d.num_sub; ++i) apply_k_feat<-SIGN>(acc_wk, kb, d.sub_p[i] * 64 + (d.sub_sq[i] ^ fl));
        for (int i = 0; i < d.num_add; ++i) apply_k_feat<+SIGN>(acc_wk, kb, d.add_p[i] * 64 + (d.add_sq[i] ^ fl));
    }

    template <int SIGN>
    inline void apply_bk_delta(const AccDelta& d) const {
        const int kb = d.kb_b, fl = d.flip_b;
        for (int i = 0; i < d.num_sub; ++i) {
            int p = d.sub_p[i];
            int pf = (p < 6) ? (p + 6) : (p - 6);
            apply_k_feat<-SIGN>(acc_bk, kb, pf * 64 + ((d.sub_sq[i] ^ 56) ^ fl));
        }
        for (int i = 0; i < d.num_add; ++i) {
            int p = d.add_p[i];
            int pf = (p < 6) ? (p + 6) : (p - 6);
            apply_k_feat<+SIGN>(acc_bk, kb, pf * 64 + ((d.add_sq[i] ^ 56) ^ fl));
        }
    }

    inline void undo_wk_delta_inplace(const AccDelta& d) const { apply_wk_delta<-1>(d); }
    inline void undo_bk_delta_inplace(const AccDelta& d) const { apply_bk_delta<-1>(d); }

    void refresh_g_acc() const {
        std::memcpy(acc_lin, NET.b_lin, sizeof(acc_lin));
        if (!NET.ray_lut_valid) std::memcpy(acc_ray, NET.b1_ray, sizeof(acc_ray));
        for (int p = 0; p < 12; ++p) {
            U64 b = bb[p];
            while (b) {
                int sq = pop_lsb(b);
                int f = p * 64 + sq;
                apply_lin_feat<+1>(f);
                if (!NET.ray_lut_valid) {
                    if (NET.ray_occ_uniform) apply_ray_sq<+1>(sq);
                    else apply_ray_feat<+1>(f);
                }
            }
        }
        synced_g_ply = acc_ply;
    }

    void refresh_wk_acc() const {
        FinnyEntry& fe = finny_w[flip_w != 0 ? 1 : 0][kb_w];
        if (!fe.valid) {
            std::memcpy(fe.acc, NET.b1_k[kb_w], sizeof(fe.acc));
            for (int p = 0; p < 12; ++p) {
                fe.bb[p] = bb[p];
                U64 b = bb[p];
                while (b) {
                    int sq = pop_lsb(b);
                    apply_k_feat<+1>(fe.acc, kb_w, p * 64 + (sq ^ flip_w));
                }
            }
            fe.valid = true;
        } else {
            for (int p = 0; p < 12; ++p) {
                U64 diff = fe.bb[p] ^ bb[p];
                if (!diff) continue;
                U64 rem = diff & fe.bb[p];
                U64 add = diff & bb[p];
                while (rem) { int sq = pop_lsb(rem); apply_k_feat<-1>(fe.acc, kb_w, p * 64 + (sq ^ flip_w)); }
                while (add) { int sq = pop_lsb(add); apply_k_feat<+1>(fe.acc, kb_w, p * 64 + (sq ^ flip_w)); }
                fe.bb[p] = bb[p];
            }
        }
        std::memcpy(acc_wk, fe.acc, sizeof(acc_wk));
        synced_wk_ply = acc_ply;
    }

    void refresh_bk_acc() const {
        FinnyEntry& fe = finny_b[flip_b != 0 ? 1 : 0][kb_b];
        if (!fe.valid) {
            std::memcpy(fe.acc, NET.b1_k[kb_b], sizeof(fe.acc));
            for (int p = 0; p < 12; ++p) {
                fe.bb[p] = bb[p];
                int pf = (p < 6) ? (p + 6) : (p - 6);
                U64 b = bb[p];
                while (b) {
                    int sq = pop_lsb(b);
                    apply_k_feat<+1>(fe.acc, kb_b, pf * 64 + ((sq ^ 56) ^ flip_b));
                }
            }
            fe.valid = true;
        } else {
            for (int p = 0; p < 12; ++p) {
                U64 diff = fe.bb[p] ^ bb[p];
                if (!diff) continue;
                int pf = (p < 6) ? (p + 6) : (p - 6);
                U64 rem = diff & fe.bb[p];
                U64 add = diff & bb[p];
                while (rem) { int sq = pop_lsb(rem); apply_k_feat<-1>(fe.acc, kb_b, pf * 64 + ((sq ^ 56) ^ flip_b)); }
                while (add) { int sq = pop_lsb(add); apply_k_feat<+1>(fe.acc, kb_b, pf * 64 + ((sq ^ 56) ^ flip_b)); }
                fe.bb[p] = bb[p];
            }
        }
        std::memcpy(acc_bk, fe.acc, sizeof(acc_bk));
        synced_bk_ply = acc_ply;
    }

    void refresh_all_acc() const {
        refresh_g_acc();
        refresh_wk_acc();
        refresh_bk_acc();
    }

    inline void ensure_acc_synced() const {
        if (__builtin_expect(synced_g_ply < acc_ply, 1)) {
            if (synced_g_ply < 0) {
                refresh_g_acc();
            } else {
                while (synced_g_ply < acc_ply) {
                    apply_g_delta_inplace(delta_stack[synced_g_ply + 1]);
                    ++synced_g_ply;
                }
            }
        }
        if (__builtin_expect(synced_wk_ply < acc_ply, 1)) {
            bool need_ref = (synced_wk_ply < 0);
            if (!need_ref) {
                for (int q = synced_wk_ply + 1; q <= acc_ply; ++q) {
                    if (delta_stack[q].wk_refresh) { need_ref = true; break; }
                }
            }
            if (__builtin_expect(!need_ref, 1)) {
                while (synced_wk_ply < acc_ply) {
                    apply_wk_delta<+1>(delta_stack[synced_wk_ply + 1]);
                    ++synced_wk_ply;
                }
            } else {
                refresh_wk_acc();
            }
        }
        if (__builtin_expect(synced_bk_ply < acc_ply, 1)) {
            bool need_ref = (synced_bk_ply < 0);
            if (!need_ref) {
                for (int q = synced_bk_ply + 1; q <= acc_ply; ++q) {
                    if (delta_stack[q].bk_refresh) { need_ref = true; break; }
                }
            }
            if (__builtin_expect(!need_ref, 1)) {
                while (synced_bk_ply < acc_ply) {
                    apply_bk_delta<+1>(delta_stack[synced_bk_ply + 1]);
                    ++synced_bk_ply;
                }
            } else {
                refresh_bk_acc();
            }
        }
    }

    bool verify_acc() const {
        ensure_acc_synced();
        int32_t r_lin[PureNetV21::LIN_DIM];
        int8_t r_ray[PureNetV21::N_RAY];
        int16_t r_wk[PureNetV21::H_K], r_bk[PureNetV21::H_K];
        std::memcpy(r_lin, NET.b_lin, sizeof(r_lin));
        std::memcpy(r_ray, NET.b1_ray, sizeof(r_ray));
        std::memcpy(r_wk, NET.b1_k[kb_w], sizeof(r_wk));
        std::memcpy(r_bk, NET.b1_k[kb_b], sizeof(r_bk));
        for (int p = 0; p < 12; ++p) {
            U64 b = bb[p];
            int pf = (p < 6) ? (p + 6) : (p - 6);
            while (b) {
                int sq = pop_lsb(b);
                int f = p * 64 + sq;
                for (int i = 0; i < PureNetV21::LIN_DIM; ++i) r_lin[i] += NET.W_lin[f][i];
                if (NET.ray_occ_uniform) {
                    for (int k = NET.sq_ray_ptr[sq], en = NET.sq_ray_ptr[sq + 1]; k < en; ++k)
                        r_ray[NET.sq_ray_nz[k].row] += NET.sq_ray_nz[k].val;
                } else {
                    for (int k = NET.feat_ray_ptr[f], en = NET.feat_ray_ptr[f + 1]; k < en; ++k)
                        r_ray[NET.feat_ray_nz[k].row] += NET.feat_ray_nz[k].val;
                }
                int iw = kb_w * PureNetV21::IN_DIM + p * 64 + (sq ^ flip_w);
                for (int k = NET.wk_col_ptr[iw], en = NET.wk_col_ptr[iw + 1]; k < en; ++k)
                    r_wk[NET.wk_nz[k].row] += NET.wk_nz[k].val;
                int ib = kb_b * PureNetV21::IN_DIM + pf * 64 + ((sq ^ 56) ^ flip_b);
                for (int k = NET.wk_col_ptr[ib], en = NET.wk_col_ptr[ib + 1]; k < en; ++k)
                    r_bk[NET.wk_nz[k].row] += NET.wk_nz[k].val;
            }
        }
        if (std::memcmp(r_lin, acc_lin, sizeof(r_lin)) != 0) return false;
        if (!NET.ray_lut_valid && std::memcmp(r_ray, acc_ray, sizeof(r_ray)) != 0) return false;
        if (std::memcmp(r_wk, acc_wk, sizeof(r_wk)) != 0) return false;
        if (std::memcmp(r_bk, acc_bk, sizeof(r_bk)) != 0) return false;
        return true;
    }

    inline void xor_sub_hashes(int p, U64 zk) {
        const int pt = piece_type(p);
        if (pt == PAWN) {
            pawn_hash ^= zk;
        } else {
            nonpawn_hash[piece_color(p)] ^= zk;
            if (pt == KNIGHT || pt == BISHOP || pt == KING) minor_hash ^= zk;
            if (pt == ROOK || pt == QUEEN || pt == KING) major_hash ^= zk;
        }
    }

    inline void bb_put(int p, int sq) {
        U64 bit = 1ULL << sq;
        bb[p] |= bit;
        occ[piece_color(p)] |= bit;
        occ_all |= bit;
        piece[sq] = static_cast<int8_t>(p);
        const U64 zk = ZOB.psq[p][sq];
        hash ^= zk;
        xor_sub_hashes(p, zk);
    }

    inline void bb_remove(int p, int sq) {
        U64 bit = 1ULL << sq;
        bb[p] ^= bit;
        occ[piece_color(p)] ^= bit;
        occ_all ^= bit;
        piece[sq] = NO_PIECE;
        const U64 zk = ZOB.psq[p][sq];
        hash ^= zk;
        xor_sub_hashes(p, zk);
    }

    inline void bb_move(int p, int from, int to) {
        U64 mask = (1ULL << from) | (1ULL << to);
        bb[p] ^= mask;
        occ[piece_color(p)] ^= mask;
        occ_all ^= mask;
        piece[from] = NO_PIECE;
        piece[to] = static_cast<int8_t>(p);
        const U64 zk = ZOB.psq[p][from] ^ ZOB.psq[p][to];
        hash ^= zk;
        xor_sub_hashes(p, zk);
    }

    void clear() {
        std::memset(bb, 0, sizeof(bb));
        occ[0] = occ[1] = occ_all = 0;
        std::fill(std::begin(piece), std::end(piece), static_cast<int8_t>(NO_PIECE));
        stm = WHITE;
        castling = 0;
        ep_sq = -1;
        halfmove = 0;
        hash = 0;
        pawn_hash = 0;
        nonpawn_hash[0] = nonpawn_hash[1] = 0;
        minor_hash = 0;
        major_hash = 0;
        wk_sq = 4;
        bk_sq = 60;
        hist_ply = 0;
        acc_ply = 0;
        synced_g_ply = 0;
        clear_finny();
    }

    bool set_fen(const std::string& fen) {
        clear();
        std::istringstream iss(fen);
        std::string board_str, stm_str, cast_str, ep_str;
        if (!(iss >> board_str >> stm_str >> cast_str >> ep_str)) return false;

        int r = 7, f = 0;
        for (char c : board_str) {
            if (c == '/') {
                --r; f = 0;
            } else if (c >= '1' && c <= '8') {
                f += (c - '0');
            } else {
                int p = NO_PIECE;
                switch (c) {
                    case 'P': p = WP; break; case 'N': p = WN; break; case 'B': p = WB; break;
                    case 'R': p = WR; break; case 'Q': p = WQ; break; case 'K': p = WK; break;
                    case 'p': p = BP; break; case 'n': p = BN; break; case 'b': p = BB; break;
                    case 'r': p = BR; break; case 'q': p = BQ; break; case 'k': p = BK; break;
                    default: return false;
                }
                int sq = r * 8 + f;
                bb_put(p, sq);
                if (p == WK) wk_sq = sq;
                else if (p == BK) bk_sq = sq;
                ++f;
            }
        }
        update_wk_meta(wk_sq);
        update_bk_meta(bk_sq);

        stm = (stm_str == "b") ? BLACK : WHITE;
        if (stm == BLACK) hash ^= ZOB.side;

        castling = 0;
        for (char c : cast_str) {
            if (c == 'K') castling |= 1;
            else if (c == 'Q') castling |= 2;
            else if (c == 'k') castling |= 4;
            else if (c == 'q') castling |= 8;
        }
        hash ^= ZOB.castling[castling];

        ep_sq = -1;
        if (ep_str.size() == 2 && ep_str[0] >= 'a' && ep_str[0] <= 'h' &&
            ep_str[1] >= '1' && ep_str[1] <= '8') {
            int candidate = (ep_str[1] - '1') * 8 + (ep_str[0] - 'a');
            if (AT.pawn_att[stm ^ 1][candidate] & bb[make_piece(stm, PAWN)]) {
                ep_sq = candidate;
                hash ^= ZOB.ep_file[ep_sq & 7];
            }
        }

        int hm = 0, fm = 1;
        if (iss >> hm) halfmove = hm;
        if (iss >> fm) (void)fm;

        hist_ply = 1;
        hash_hist[0] = hash;
        acc_ply = 0;
        refresh_all_acc();
        return true;
    }

    inline bool is_attacked(int sq, int by_color) const {
        if (AT.pawn_att[by_color ^ 1][sq] & bb[make_piece(by_color, PAWN)]) return true;
        if (AT.knight[sq] & bb[make_piece(by_color, KNIGHT)]) return true;
        if (AT.king[sq] & bb[make_piece(by_color, KING)]) return true;
        U64 rq = bb[make_piece(by_color, ROOK)] | bb[make_piece(by_color, QUEEN)];
        if (rq && (AT.rook_attacks(sq, occ_all) & rq)) return true;
        U64 bq = bb[make_piece(by_color, BISHOP)] | bb[make_piece(by_color, QUEEN)];
        if (bq && (AT.bishop_attacks(sq, occ_all) & bq)) return true;
        return false;
    }

    inline bool in_check(int color) const {
        return is_attacked(color == WHITE ? wk_sq : bk_sq, color ^ 1);
    }

    inline U64 slider_blockers(int slider_color, int ksq) const {
        U64 blockers = 0;
        U64 snipers = (AT.rook_attacks(ksq, 0) & (bb[make_piece(slider_color, ROOK)] | bb[make_piece(slider_color, QUEEN)])) |
                      (AT.bishop_attacks(ksq, 0) & (bb[make_piece(slider_color, BISHOP)] | bb[make_piece(slider_color, QUEEN)]));
        U64 occ_no_snipers = occ_all ^ snipers;
        while (snipers) {
            int s = pop_lsb(snipers);
            U64 b = AT.between_bb[ksq][s] & occ_no_snipers;
            if (b && !(b & (b - 1))) {
                blockers |= b;
            }
        }
        return blockers;
    }

    inline bool has_non_pawn_material(int c) const {
        return (bb[make_piece(c, KNIGHT)] | bb[make_piece(c, BISHOP)] |
                bb[make_piece(c, ROOK)] | bb[make_piece(c, QUEEN)]) != 0;
    }

    inline bool is_insufficient_material() const {
        if (bb[WP] | bb[BP] | bb[WR] | bb[BR] | bb[WQ] | bb[BQ]) return false;
        int wn = popcount(bb[WN]), bn = popcount(bb[BN]);
        int wb = popcount(bb[WB]), bb_cnt = popcount(bb[BB]);
        int total_minors = wn + bn + wb + bb_cnt;
        if (total_minors <= 1) return true;
        if (total_minors == 2 && wn == 0 && bn == 0 && wb == 1 && bb_cnt == 1) {
            int s1 = lsb(bb[WB]);
            int s2 = lsb(bb[BB]);
            if (((s1 / 8 + s1 % 8) & 1) == ((s2 / 8 + s2 % 8) & 1)) return true;
        }
        return false;
    }

    inline bool is_repetition(int ply) const {
        if (hist_ply < 5 || halfmove < 4) return false;
        int limit = std::max(0, hist_ply - 1 - halfmove);
        int count = 0;
        for (int i = hist_ply - 5; i >= limit; i -= 2) {
            if (hash_hist[i] == hash) {
                if (hist_ply - 1 - i <= ply) return true;
                if (++count >= 2) return true;
            }
        }
        return false;
    }

    // 100% Pure Handwritten Neural Network Evaluation (zero classical features)
    inline int evaluate() const {
        ensure_acc_synced();
        const PureNetV21::PawnBlockEntry& pe = get_pawn_block();
        return NET.forward(bb, acc_lin, acc_ray, pe, acc_wk, acc_bk, stm, castling, halfmove);
    }

    bool is_pseudo_legal(Move m) const {
        if (m == MOVE_NONE) return false;
        const int from = move_from(m);
        const int to = move_to(m);
        const uint32_t flags = move_flags(m);
        const int p = piece[from];
        if (p == NO_PIECE || piece_color(p) != stm) return false;
        const int pt = piece_type(p);
        const int them = stm ^ 1;

        if (flags == MF_CASTLE_K) {
            if (pt != KING) return false;
            if (stm == WHITE) {
                return from == 4 && to == 6 && (castling & 1) && !(occ_all & 0x0000000000000060ULL) &&
                       !is_attacked(4, BLACK) && !is_attacked(5, BLACK) && !is_attacked(6, BLACK);
            } else {
                return from == 60 && to == 62 && (castling & 4) && !(occ_all & 0x6000000000000000ULL) &&
                       !is_attacked(60, WHITE) && !is_attacked(61, WHITE) && !is_attacked(62, WHITE);
            }
        }
        if (flags == MF_CASTLE_Q) {
            if (pt != KING) return false;
            if (stm == WHITE) {
                return from == 4 && to == 2 && (castling & 2) && !(occ_all & 0x000000000000000EULL) &&
                       !is_attacked(4, BLACK) && !is_attacked(3, BLACK) && !is_attacked(2, BLACK);
            } else {
                return from == 60 && to == 58 && (castling & 8) && !(occ_all & 0x0E00000000000000ULL) &&
                       !is_attacked(60, WHITE) && !is_attacked(59, WHITE) && !is_attacked(58, WHITE);
            }
        }
        if (flags == MF_EP) {
            return pt == PAWN && to == ep_sq && (AT.pawn_att[stm][from] & (1ULL << to)) != 0;
        }

        if (is_capture(m)) {
            if (piece[to] == NO_PIECE || piece_color(piece[to]) != them || piece_type(piece[to]) == KING) return false;
        } else {
            if (piece[to] != NO_PIECE) return false;
        }

        if (pt == PAWN) {
            const int to_r = to >> 3;
            const bool on_promo = (stm == WHITE) ? (to_r == 7) : (to_r == 0);
            if (is_promo(m) != on_promo) return false;
            if (flags == MF_DOUBLE_PUSH) {
                if (stm == WHITE) return (from >> 3) == 1 && to == from + 16 && piece[from + 8] == NO_PIECE;
                else              return (from >> 3) == 6 && to == from - 16 && piece[from - 8] == NO_PIECE;
            }
            if (is_capture(m)) return (AT.pawn_att[stm][from] & (1ULL << to)) != 0;
            return to == (stm == WHITE ? from + 8 : from - 8);
        }

        if (is_promo(m) || flags == MF_DOUBLE_PUSH) return false;
        U64 att = 0;
        if (pt == KNIGHT) att = AT.knight[from];
        else if (pt == BISHOP) att = AT.bishop_attacks(from, occ_all);
        else if (pt == ROOK) att = AT.rook_attacks(from, occ_all);
        else if (pt == QUEEN) att = AT.queen_attacks(from, occ_all);
        else att = AT.king[from];
        return (att & (1ULL << to)) != 0;
    }

    bool make_move(Move m, UndoInfo& u, bool skip_check_test = false) {
        u.castling = castling;
        u.ep_sq = ep_sq;
        u.halfmove = halfmove;
        u.captured = NO_PIECE;
        u.wk_sq = static_cast<uint8_t>(wk_sq);
        u.bk_sq = static_cast<uint8_t>(bk_sq);
        u.pushed_acc = 0;
        u.hash = hash;

        if (ep_sq != -1) {
            hash ^= ZOB.ep_file[ep_sq & 7];
            ep_sq = -1;
        }
        hash ^= ZOB.castling[castling];

        const int from = move_from(m);
        const int to = move_to(m);
        const uint32_t flags = move_flags(m);
        const int us = stm;
        const int them = us ^ 1;
        const int p = piece[from];

        ++halfmove;
        if (piece_type(p) == PAWN) halfmove = 0;

        uint8_t n_sub = 0, n_add = 0;
        int8_t sp[2]{}, ssq[2]{}, ap[2]{}, asq[2]{};

        if (flags == MF_EP) {
            int cap_sq = (us == WHITE) ? (to - 8) : (to + 8);
            int cap_p = make_piece(them, PAWN);
            u.captured = static_cast<int8_t>(cap_p);
            bb_remove(cap_p, cap_sq);
            bb_move(p, from, to);
            halfmove = 0;
            sp[0] = static_cast<int8_t>(cap_p); ssq[0] = static_cast<int8_t>(cap_sq);
            sp[1] = static_cast<int8_t>(p);     ssq[1] = static_cast<int8_t>(from);
            ap[0] = static_cast<int8_t>(p);     asq[0] = static_cast<int8_t>(to);
            n_sub = 2; n_add = 1;
        } else if (flags == MF_CASTLE_K) {
            bb_move(p, from, to);
            int rook = make_piece(us, ROOK);
            int rf = (us == WHITE) ? 7 : 63;
            int rt = (us == WHITE) ? 5 : 61;
            bb_move(rook, rf, rt);
            sp[0] = static_cast<int8_t>(p);    ssq[0] = static_cast<int8_t>(from);
            sp[1] = static_cast<int8_t>(rook); ssq[1] = static_cast<int8_t>(rf);
            ap[0] = static_cast<int8_t>(p);    asq[0] = static_cast<int8_t>(to);
            ap[1] = static_cast<int8_t>(rook); asq[1] = static_cast<int8_t>(rt);
            n_sub = 2; n_add = 2;
        } else if (flags == MF_CASTLE_Q) {
            bb_move(p, from, to);
            int rook = make_piece(us, ROOK);
            int rf = (us == WHITE) ? 0 : 56;
            int rt = (us == WHITE) ? 3 : 59;
            bb_move(rook, rf, rt);
            sp[0] = static_cast<int8_t>(p);    ssq[0] = static_cast<int8_t>(from);
            sp[1] = static_cast<int8_t>(rook); ssq[1] = static_cast<int8_t>(rf);
            ap[0] = static_cast<int8_t>(p);    asq[0] = static_cast<int8_t>(to);
            ap[1] = static_cast<int8_t>(rook); asq[1] = static_cast<int8_t>(rt);
            n_sub = 2; n_add = 2;
        } else {
            if (is_capture(m)) {
                int cap_p = piece[to];
                u.captured = static_cast<int8_t>(cap_p);
                bb_remove(cap_p, to);
                halfmove = 0;
                sp[n_sub] = static_cast<int8_t>(cap_p);
                ssq[n_sub] = static_cast<int8_t>(to);
                ++n_sub;
            }
            if (is_promo(m)) {
                int np = make_piece(us, promo_piece_type(m));
                bb_remove(p, from);
                bb_put(np, to);
                halfmove = 0;
                sp[n_sub] = static_cast<int8_t>(p);  ssq[n_sub] = static_cast<int8_t>(from); ++n_sub;
                ap[0] = static_cast<int8_t>(np);     asq[0] = static_cast<int8_t>(to);       n_add = 1;
            } else {
                bb_move(p, from, to);
                sp[n_sub] = static_cast<int8_t>(p);  ssq[n_sub] = static_cast<int8_t>(from); ++n_sub;
                ap[0] = static_cast<int8_t>(p);      asq[0] = static_cast<int8_t>(to);       n_add = 1;
                if (flags == MF_DOUBLE_PUSH) {
                    int ep = (us == WHITE) ? (from + 8) : (from - 8);
                    if (AT.pawn_att[us][ep] & bb[make_piece(them, PAWN)]) {
                        ep_sq = ep;
                        hash ^= ZOB.ep_file[ep_sq & 7];
                    }
                }
            }
        }

        if (p == WK) update_wk_meta(to);
        else if (p == BK) update_bk_meta(to);

        castling &= CASTLE_MASK[from] & CASTLE_MASK[to];
        hash ^= ZOB.castling[castling];
        stm = them;
        hash ^= ZOB.side;

        if (hist_ply < MAX_HIST) hash_hist[hist_ply] = hash;
        ++hist_ply;

        if (!skip_check_test && in_check(us)) {
            unmake_move(m, u);
            return false;
        }

        // Lazy accumulator push (ZERO neural math until evaluate() is actually called!)
        if (acc_ply + 1 < ACC_STACK_SIZE) {
            ++acc_ply;
            u.pushed_acc = 1;
            AccDelta& d = delta_stack[acc_ply];
            d.kb_w = static_cast<int8_t>(kb_w); d.flip_w = static_cast<int8_t>(flip_w);
            d.kb_b = static_cast<int8_t>(kb_b); d.flip_b = static_cast<int8_t>(flip_b);
            d.num_sub = n_sub; d.num_add = n_add;
            d.sub_p[0] = sp[0]; d.sub_sq[0] = ssq[0];
            d.sub_p[1] = sp[1]; d.sub_sq[1] = ssq[1];
            d.add_p[0] = ap[0]; d.add_sq[0] = asq[0];
            d.add_p[1] = ap[1]; d.add_sq[1] = asq[1];
            d.wk_refresh = (p == WK) ? 1 : 0;
            d.bk_refresh = (p == BK) ? 1 : 0;
        }
        return true;
    }

    void unmake_move(Move m, const UndoInfo& u) {
        if (u.pushed_acc) {
            const AccDelta& d = delta_stack[acc_ply];
            if (synced_g_ply == acc_ply) {
                undo_g_delta_inplace(d);
                --synced_g_ply;
            }
            if (synced_wk_ply == acc_ply) {
                if (d.wk_refresh) synced_wk_ply = -1;
                else {
                    undo_wk_delta_inplace(d);
                    --synced_wk_ply;
                }
            }
            if (synced_bk_ply == acc_ply) {
                if (d.bk_refresh) synced_bk_ply = -1;
                else {
                    undo_bk_delta_inplace(d);
                    --synced_bk_ply;
                }
            }
            --acc_ply;
        }
        --hist_ply;
        stm ^= 1;
        const int us = stm;
        const int from = move_from(m);
        const int to = move_to(m);
        const uint32_t flags = move_flags(m);

        if (flags == MF_EP) {
            int p = make_piece(us, PAWN);
            bb_move(p, to, from);
            int cap_sq = (us == WHITE) ? (to - 8) : (to + 8);
            bb_put(u.captured, cap_sq);
        } else if (flags == MF_CASTLE_K) {
            int k = make_piece(us, KING);
            int r = make_piece(us, ROOK);
            bb_move(k, to, from);
            if (us == WHITE) bb_move(r, 5, 7);
            else             bb_move(r, 61, 63);
        } else if (flags == MF_CASTLE_Q) {
            int k = make_piece(us, KING);
            int r = make_piece(us, ROOK);
            bb_move(k, to, from);
            if (us == WHITE) bb_move(r, 3, 0);
            else             bb_move(r, 59, 56);
        } else {
            if (is_promo(m)) {
                bb_remove(piece[to], to);
                bb_put(make_piece(us, PAWN), from);
            } else {
                bb_move(piece[to], to, from);
            }
            if (u.captured != NO_PIECE) {
                bb_put(u.captured, to);
            }
        }

        if (wk_sq != u.wk_sq) update_wk_meta(u.wk_sq);
        if (bk_sq != u.bk_sq) update_bk_meta(u.bk_sq);
        castling = u.castling;
        ep_sq = u.ep_sq;
        halfmove = u.halfmove;
        hash = u.hash;
    }

    // Used only by UCI `position ... moves ...` so acc_ply stays 0 regardless of game length
    void make_move_root(Move m) {
        UndoInfo u;
        if (make_move(m, u)) {
            ensure_acc_synced();
            acc_ply = 0;
            synced_g_ply = 0;
            synced_wk_ply = 0;
            synced_bk_ply = 0;
        }
    }

    void make_null_move(UndoInfo& u) {
        u.castling = castling;
        u.ep_sq = ep_sq;
        u.halfmove = halfmove;
        u.captured = NO_PIECE;
        u.pushed_acc = 0;
        u.hash = hash;
        if (ep_sq != -1) {
            hash ^= ZOB.ep_file[ep_sq & 7];
            ep_sq = -1;
        }
        ++halfmove;
        stm ^= 1;
        hash ^= ZOB.side;
        if (hist_ply < MAX_HIST) hash_hist[hist_ply] = hash;
        ++hist_ply;
    }

    void unmake_null_move(const UndoInfo& u) {
        --hist_ply;
        stm ^= 1;
        castling = u.castling;
        ep_sq = u.ep_sq;
        halfmove = u.halfmove;
        hash = u.hash;
    }

    template <bool CapturesOnly>
    int generate_moves(Move* list) const {
        int count = 0;
        const int us = stm;
        const int them = us ^ 1;
        const U64 own = occ[us];
        const U64 enemy = occ[them];
        const U64 empty = ~occ_all;
        const U64 target_mask = CapturesOnly ? enemy : ~own;

        // 1. Pawns
        U64 pawns = bb[make_piece(us, PAWN)];
        if (us == WHITE) {
            U64 promo_p = pawns & RANK_7;
            U64 non_promo = pawns & ~RANK_7;
            if (!CapturesOnly) {
                U64 single = (non_promo << 8) & empty;
                U64 dbl = ((single & RANK_3) << 8) & empty;
                while (single) {
                    int to = pop_lsb(single);
                    list[count++] = encode_move(to - 8, to, MF_QUIET);
                }
                while (dbl) {
                    int to = pop_lsb(dbl);
                    list[count++] = encode_move(to - 16, to, MF_DOUBLE_PUSH);
                }
            }
            U64 cap_l = ((non_promo & NOT_FILE_A) << 7) & enemy;
            U64 cap_r = ((non_promo & NOT_FILE_H) << 9) & enemy;
            while (cap_l) { int to = pop_lsb(cap_l); list[count++] = encode_move(to - 7, to, MF_CAPTURE); }
            while (cap_r) { int to = pop_lsb(cap_r); list[count++] = encode_move(to - 9, to, MF_CAPTURE); }
            if (ep_sq != -1) {
                U64 ep_att = AT.pawn_att[BLACK][ep_sq] & non_promo;
                while (ep_att) { int from = pop_lsb(ep_att); list[count++] = encode_move(from, ep_sq, MF_EP); }
            }
            if (promo_p) {
                U64 push_pr = (promo_p << 8) & empty;
                while (push_pr) {
                    int to = pop_lsb(push_pr);
                    list[count++] = encode_move(to - 8, to, MF_PROMO_Q);
                    if (!CapturesOnly) {
                        list[count++] = encode_move(to - 8, to, MF_PROMO_R);
                        list[count++] = encode_move(to - 8, to, MF_PROMO_B);
                        list[count++] = encode_move(to - 8, to, MF_PROMO_N);
                    }
                }
                U64 cl_pr = ((promo_p & NOT_FILE_A) << 7) & enemy;
                while (cl_pr) {
                    int to = pop_lsb(cl_pr);
                    list[count++] = encode_move(to - 7, to, MF_PROMO_CAP_Q);
                    list[count++] = encode_move(to - 7, to, MF_PROMO_CAP_R);
                    list[count++] = encode_move(to - 7, to, MF_PROMO_CAP_B);
                    list[count++] = encode_move(to - 7, to, MF_PROMO_CAP_N);
                }
                U64 cr_pr = ((promo_p & NOT_FILE_H) << 9) & enemy;
                while (cr_pr) {
                    int to = pop_lsb(cr_pr);
                    list[count++] = encode_move(to - 9, to, MF_PROMO_CAP_Q);
                    list[count++] = encode_move(to - 9, to, MF_PROMO_CAP_R);
                    list[count++] = encode_move(to - 9, to, MF_PROMO_CAP_B);
                    list[count++] = encode_move(to - 9, to, MF_PROMO_CAP_N);
                }
            }
        } else {
            U64 promo_p = pawns & RANK_2;
            U64 non_promo = pawns & ~RANK_2;
            if (!CapturesOnly) {
                U64 single = (non_promo >> 8) & empty;
                U64 dbl = ((single & RANK_6) >> 8) & empty;
                while (single) {
                    int to = pop_lsb(single);
                    list[count++] = encode_move(to + 8, to, MF_QUIET);
                }
                while (dbl) {
                    int to = pop_lsb(dbl);
                    list[count++] = encode_move(to + 16, to, MF_DOUBLE_PUSH);
                }
            }
            U64 cap_l = ((non_promo & NOT_FILE_A) >> 9) & enemy;
            U64 cap_r = ((non_promo & NOT_FILE_H) >> 7) & enemy;
            while (cap_l) { int to = pop_lsb(cap_l); list[count++] = encode_move(to + 9, to, MF_CAPTURE); }
            while (cap_r) { int to = pop_lsb(cap_r); list[count++] = encode_move(to + 7, to, MF_CAPTURE); }
            if (ep_sq != -1) {
                U64 ep_att = AT.pawn_att[WHITE][ep_sq] & non_promo;
                while (ep_att) { int from = pop_lsb(ep_att); list[count++] = encode_move(from, ep_sq, MF_EP); }
            }
            if (promo_p) {
                U64 push_pr = (promo_p >> 8) & empty;
                while (push_pr) {
                    int to = pop_lsb(push_pr);
                    list[count++] = encode_move(to + 8, to, MF_PROMO_Q);
                    if (!CapturesOnly) {
                        list[count++] = encode_move(to + 8, to, MF_PROMO_R);
                        list[count++] = encode_move(to + 8, to, MF_PROMO_B);
                        list[count++] = encode_move(to + 8, to, MF_PROMO_N);
                    }
                }
                U64 cl_pr = ((promo_p & NOT_FILE_A) >> 9) & enemy;
                while (cl_pr) {
                    int to = pop_lsb(cl_pr);
                    list[count++] = encode_move(to + 9, to, MF_PROMO_CAP_Q);
                    list[count++] = encode_move(to + 9, to, MF_PROMO_CAP_R);
                    list[count++] = encode_move(to + 9, to, MF_PROMO_CAP_B);
                    list[count++] = encode_move(to + 9, to, MF_PROMO_CAP_N);
                }
                U64 cr_pr = ((promo_p & NOT_FILE_H) >> 7) & enemy;
                while (cr_pr) {
                    int to = pop_lsb(cr_pr);
                    list[count++] = encode_move(to + 7, to, MF_PROMO_CAP_Q);
                    list[count++] = encode_move(to + 7, to, MF_PROMO_CAP_R);
                    list[count++] = encode_move(to + 7, to, MF_PROMO_CAP_B);
                    list[count++] = encode_move(to + 7, to, MF_PROMO_CAP_N);
                }
            }
        }

        // 2. Knights
        U64 knights = bb[make_piece(us, KNIGHT)];
        while (knights) {
            int from = pop_lsb(knights);
            U64 att = AT.knight[from] & target_mask;
            while (att) {
                int to = pop_lsb(att);
                list[count++] = encode_move(from, to, (enemy & (1ULL << to)) ? MF_CAPTURE : MF_QUIET);
            }
        }

        // 3. Bishops
        U64 bishops = bb[make_piece(us, BISHOP)];
        while (bishops) {
            int from = pop_lsb(bishops);
            U64 att = AT.bishop_attacks(from, occ_all) & target_mask;
            while (att) {
                int to = pop_lsb(att);
                list[count++] = encode_move(from, to, (enemy & (1ULL << to)) ? MF_CAPTURE : MF_QUIET);
            }
        }

        // 4. Rooks
        U64 rooks = bb[make_piece(us, ROOK)];
        while (rooks) {
            int from = pop_lsb(rooks);
            U64 att = AT.rook_attacks(from, occ_all) & target_mask;
            while (att) {
                int to = pop_lsb(att);
                list[count++] = encode_move(from, to, (enemy & (1ULL << to)) ? MF_CAPTURE : MF_QUIET);
            }
        }

        // 5. Queens
        U64 queens = bb[make_piece(us, QUEEN)];
        while (queens) {
            int from = pop_lsb(queens);
            U64 att = AT.queen_attacks(from, occ_all) & target_mask;
            while (att) {
                int to = pop_lsb(att);
                list[count++] = encode_move(from, to, (enemy & (1ULL << to)) ? MF_CAPTURE : MF_QUIET);
            }
        }

        // 6. King + Castling
        int ksq = (us == WHITE) ? wk_sq : bk_sq;
        U64 katt = AT.king[ksq] & target_mask;
        while (katt) {
            int to = pop_lsb(katt);
            list[count++] = encode_move(ksq, to, (enemy & (1ULL << to)) ? MF_CAPTURE : MF_QUIET);
        }
        if (!CapturesOnly) {
            if (us == WHITE) {
                if ((castling & 1) && !(occ_all & 0x0000000000000060ULL) &&
                    !is_attacked(4, BLACK) && !is_attacked(5, BLACK) && !is_attacked(6, BLACK)) {
                    list[count++] = encode_move(4, 6, MF_CASTLE_K);
                }
                if ((castling & 2) && !(occ_all & 0x000000000000000EULL) &&
                    !is_attacked(4, BLACK) && !is_attacked(3, BLACK) && !is_attacked(2, BLACK)) {
                    list[count++] = encode_move(4, 2, MF_CASTLE_Q);
                }
            } else {
                if ((castling & 4) && !(occ_all & 0x6000000000000000ULL) &&
                    !is_attacked(60, WHITE) && !is_attacked(61, WHITE) && !is_attacked(62, WHITE)) {
                    list[count++] = encode_move(60, 62, MF_CASTLE_K);
                }
                if ((castling & 8) && !(occ_all & 0x0E00000000000000ULL) &&
                    !is_attacked(60, WHITE) && !is_attacked(59, WHITE) && !is_attacked(58, WHITE)) {
                    list[count++] = encode_move(60, 58, MF_CASTLE_Q);
                }
            }
        }
        return count;
    }

    int generate_quiets(Move* list) const {
        int count = 0;
        const int us = stm;
        const U64 empty = ~occ_all;

        U64 pawns = bb[make_piece(us, PAWN)];
        if (us == WHITE) {
            U64 promo_p = pawns & RANK_7;
            U64 non_promo = pawns & ~RANK_7;
            U64 single = (non_promo << 8) & empty;
            U64 dbl = ((single & RANK_3) << 8) & empty;
            while (single) { int to = pop_lsb(single); list[count++] = encode_move(to - 8, to, MF_QUIET); }
            while (dbl)    { int to = pop_lsb(dbl);    list[count++] = encode_move(to - 16, to, MF_DOUBLE_PUSH); }
            if (promo_p) {
                U64 push_pr = (promo_p << 8) & empty;
                while (push_pr) {
                    int to = pop_lsb(push_pr);
                    list[count++] = encode_move(to - 8, to, MF_PROMO_N);
                    list[count++] = encode_move(to - 8, to, MF_PROMO_R);
                    list[count++] = encode_move(to - 8, to, MF_PROMO_B);
                }
            }
        } else {
            U64 promo_p = pawns & RANK_2;
            U64 non_promo = pawns & ~RANK_2;
            U64 single = (non_promo >> 8) & empty;
            U64 dbl = ((single & RANK_6) >> 8) & empty;
            while (single) { int to = pop_lsb(single); list[count++] = encode_move(to + 8, to, MF_QUIET); }
            while (dbl)    { int to = pop_lsb(dbl);    list[count++] = encode_move(to + 16, to, MF_DOUBLE_PUSH); }
            if (promo_p) {
                U64 push_pr = (promo_p >> 8) & empty;
                while (push_pr) {
                    int to = pop_lsb(push_pr);
                    list[count++] = encode_move(to + 8, to, MF_PROMO_N);
                    list[count++] = encode_move(to + 8, to, MF_PROMO_R);
                    list[count++] = encode_move(to + 8, to, MF_PROMO_B);
                }
            }
        }

        U64 knights = bb[make_piece(us, KNIGHT)];
        while (knights) {
            int from = pop_lsb(knights);
            U64 att = AT.knight[from] & empty;
            while (att) list[count++] = encode_move(from, pop_lsb(att), MF_QUIET);
        }

        U64 bishops = bb[make_piece(us, BISHOP)];
        while (bishops) {
            int from = pop_lsb(bishops);
            U64 att = AT.bishop_attacks(from, occ_all) & empty;
            while (att) list[count++] = encode_move(from, pop_lsb(att), MF_QUIET);
        }

        U64 rooks = bb[make_piece(us, ROOK)];
        while (rooks) {
            int from = pop_lsb(rooks);
            U64 att = AT.rook_attacks(from, occ_all) & empty;
            while (att) list[count++] = encode_move(from, pop_lsb(att), MF_QUIET);
        }

        U64 queens = bb[make_piece(us, QUEEN)];
        while (queens) {
            int from = pop_lsb(queens);
            U64 att = AT.queen_attacks(from, occ_all) & empty;
            while (att) list[count++] = encode_move(from, pop_lsb(att), MF_QUIET);
        }

        int ksq = (us == WHITE) ? wk_sq : bk_sq;
        U64 katt = AT.king[ksq] & empty;
        while (katt) list[count++] = encode_move(ksq, pop_lsb(katt), MF_QUIET);

        if (us == WHITE) {
            if ((castling & 1) && !(occ_all & 0x0000000000000060ULL) &&
                !is_attacked(4, BLACK) && !is_attacked(5, BLACK) && !is_attacked(6, BLACK)) {
                list[count++] = encode_move(4, 6, MF_CASTLE_K);
            }
            if ((castling & 2) && !(occ_all & 0x000000000000000EULL) &&
                !is_attacked(4, BLACK) && !is_attacked(3, BLACK) && !is_attacked(2, BLACK)) {
                list[count++] = encode_move(4, 2, MF_CASTLE_Q);
            }
        } else {
            if ((castling & 4) && !(occ_all & 0x6000000000000000ULL) &&
                !is_attacked(60, WHITE) && !is_attacked(61, WHITE) && !is_attacked(62, WHITE)) {
                list[count++] = encode_move(60, 62, MF_CASTLE_K);
            }
            if ((castling & 8) && !(occ_all & 0x0E00000000000000ULL) &&
                !is_attacked(60, WHITE) && !is_attacked(59, WHITE) && !is_attacked(58, WHITE)) {
                list[count++] = encode_move(60, 58, MF_CASTLE_Q);
            }
        }
        return count;
    }

    int generate_quiet_checks(Move* list) const {
        int count = 0;
        const int us = stm;
        const int them = us ^ 1;
        const int enemy_ksq = (them == WHITE) ? wk_sq : bk_sq;
        const U64 empty = ~occ_all;
        const U64 dc_cand = slider_blockers(us, enemy_ksq);

        const U64 chk_p = AT.pawn_att[them][enemy_ksq] & empty;
        const U64 chk_n = AT.knight[enemy_ksq] & empty;
        const U64 chk_b = AT.bishop_attacks(enemy_ksq, occ_all) & empty;
        const U64 chk_r = AT.rook_attacks(enemy_ksq, occ_all) & empty;
        const U64 chk_q = chk_b | chk_r;

        // 1. Pawns (non-promotion quiet pushes giving direct or discovered check)
        U64 pawns = bb[make_piece(us, PAWN)] & (us == WHITE ? ~RANK_7 : ~RANK_2);
        if (us == WHITE) {
            U64 single = (pawns << 8) & empty;
            U64 dbl = ((single & RANK_3) << 8) & empty;
            U64 s_chk = single & chk_p;
            while (s_chk) { int to = pop_lsb(s_chk); list[count++] = encode_move(to - 8, to, MF_QUIET); }
            U64 d_chk = dbl & chk_p;
            while (d_chk) { int to = pop_lsb(d_chk); list[count++] = encode_move(to - 16, to, MF_DOUBLE_PUSH); }
            U64 dc_p = pawns & dc_cand;
            while (dc_p) {
                int from = pop_lsb(dc_p);
                int to = from + 8;
                if ((empty & (1ULL << to)) && !(AT.line_bb[from][to] & (1ULL << enemy_ksq))) {
                    if (!(chk_p & (1ULL << to))) list[count++] = encode_move(from, to, MF_QUIET);
                    if ((from >> 3) == 1 && (empty & (1ULL << (from + 16))) && !(chk_p & (1ULL << (from + 16)))) {
                        list[count++] = encode_move(from, from + 16, MF_DOUBLE_PUSH);
                    }
                }
            }
        } else {
            U64 single = (pawns >> 8) & empty;
            U64 dbl = ((single & RANK_6) >> 8) & empty;
            U64 s_chk = single & chk_p;
            while (s_chk) { int to = pop_lsb(s_chk); list[count++] = encode_move(to + 8, to, MF_QUIET); }
            U64 d_chk = dbl & chk_p;
            while (d_chk) { int to = pop_lsb(d_chk); list[count++] = encode_move(to + 16, to, MF_DOUBLE_PUSH); }
            U64 dc_p = pawns & dc_cand;
            while (dc_p) {
                int from = pop_lsb(dc_p);
                int to = from - 8;
                if ((empty & (1ULL << to)) && !(AT.line_bb[from][to] & (1ULL << enemy_ksq))) {
                    if (!(chk_p & (1ULL << to))) list[count++] = encode_move(from, to, MF_QUIET);
                    if ((from >> 3) == 6 && (empty & (1ULL << (from - 16))) && !(chk_p & (1ULL << (from - 16)))) {
                        list[count++] = encode_move(from, from - 16, MF_DOUBLE_PUSH);
                    }
                }
            }
        }

        // 2. Knights
        U64 knights = bb[make_piece(us, KNIGHT)];
        while (knights) {
            int from = pop_lsb(knights);
            U64 att = (dc_cand & (1ULL << from)) ? (AT.knight[from] & empty) : (AT.knight[from] & chk_n);
            while (att) list[count++] = encode_move(from, pop_lsb(att), MF_QUIET);
        }

        // 3. Bishops
        U64 bishops = bb[make_piece(us, BISHOP)];
        while (bishops) {
            int from = pop_lsb(bishops);
            U64 att = AT.bishop_attacks(from, occ_all);
            att = (dc_cand & (1ULL << from)) ? (att & empty) : (att & chk_b);
            while (att) list[count++] = encode_move(from, pop_lsb(att), MF_QUIET);
        }

        // 4. Rooks
        U64 rooks = bb[make_piece(us, ROOK)];
        while (rooks) {
            int from = pop_lsb(rooks);
            U64 att = AT.rook_attacks(from, occ_all);
            att = (dc_cand & (1ULL << from)) ? (att & empty) : (att & chk_r);
            while (att) list[count++] = encode_move(from, pop_lsb(att), MF_QUIET);
        }

        // 5. Queens
        U64 queens = bb[make_piece(us, QUEEN)];
        while (queens) {
            int from = pop_lsb(queens);
            U64 att = AT.queen_attacks(from, occ_all) & chk_q;
            while (att) list[count++] = encode_move(from, pop_lsb(att), MF_QUIET);
        }

        // 6. King discovered checks
        int ksq = (us == WHITE) ? wk_sq : bk_sq;
        if (dc_cand & (1ULL << ksq)) {
            U64 katt = AT.king[ksq] & empty;
            while (katt) {
                int to = pop_lsb(katt);
                if (!(AT.line_bb[ksq][to] & (1ULL << enemy_ksq))) {
                    list[count++] = encode_move(ksq, to, MF_QUIET);
                }
            }
        }
        return count;
    }


    inline U64 attackers_to(int sq, U64 occ_mask) const {
        return (AT.pawn_att[BLACK][sq] & bb[WP]) |
               (AT.pawn_att[WHITE][sq] & bb[BP]) |
               (AT.knight[sq] & (bb[WN] | bb[BN])) |
               (AT.king[sq] & (bb[WK] | bb[BK])) |
               (AT.bishop_attacks(sq, occ_mask) & (bb[WB] | bb[BB] | bb[WQ] | bb[BQ])) |
               (AT.rook_attacks(sq, occ_mask) & (bb[WR] | bb[BR] | bb[WQ] | bb[BQ]));
    }

    bool see_ge(Move m, int threshold) const {
        int from = move_from(m);
        int to = move_to(m);
        uint32_t flags = move_flags(m);

        int value = 0;
        if (flags == MF_EP) value = NET.see_val[PAWN];
        else if (piece[to] != NO_PIECE) value = NET.see_val[piece_type(piece[to])];

        int attacker_pt = piece_type(piece[from]);
        if (is_promo(m)) {
            int ppt = promo_piece_type(m);
            value += NET.see_val[ppt] - NET.see_val[PAWN];
            attacker_pt = ppt;
        }

        int swap = value - threshold;
        if (swap < 0) return false;
        swap = NET.see_val[attacker_pt] - swap;
        if (swap <= 0) return true;

        U64 occ_m = occ_all ^ (1ULL << from);
        if (flags == MF_EP) {
            int cap_sq = (stm == WHITE) ? (to - 8) : (to + 8);
            occ_m ^= (1ULL << cap_sq);
        }

        U64 att = attackers_to(to, occ_m) & occ_m;
        const U64 diag_sliders = bb[WB] | bb[BB] | bb[WQ] | bb[BQ];
        const U64 orth_sliders = bb[WR] | bb[BR] | bb[WQ] | bb[BQ];

        int side = stm ^ 1;
        int res = 1;

        while (true) {
            U64 side_att = att & occ[side];
            if (!side_att) break;

            res ^= 1;
            int lva_pt = -1;
            int lva_sq = -1;
            for (int pt = PAWN; pt <= KING; ++pt) {
                U64 sub = side_att & bb[make_piece(side, pt)];
                if (sub) {
                    lva_pt = pt;
                    lva_sq = lsb(sub);
                    break;
                }
            }
            if (lva_pt == KING) {
                if (att & occ[side ^ 1]) res ^= 1;
                break;
            }

            swap = NET.see_val[lva_pt] - swap;
            if (swap < res) break;

            occ_m ^= (1ULL << lva_sq);
            if (lva_pt == PAWN || lva_pt == BISHOP || lva_pt == QUEEN) {
                att |= AT.bishop_attacks(to, occ_m) & diag_sliders;
            }
            if (lva_pt == ROOK || lva_pt == QUEEN) {
                att |= AT.rook_attacks(to, occ_m) & orth_sliders;
            }
            att &= occ_m;
            side ^= 1;
        }
        return res != 0;
    }

    static std::string move_to_uci(Move m) {
        if (m == MOVE_NONE) return "0000";
        int f = move_from(m), t = move_to(m);
        std::string s;
        s.push_back(static_cast<char>('a' + (f & 7)));
        s.push_back(static_cast<char>('1' + (f >> 3)));
        s.push_back(static_cast<char>('a' + (t & 7)));
        s.push_back(static_cast<char>('1' + (t >> 3)));
        if (is_promo(m)) {
            static const char pc[4] = {'n', 'b', 'r', 'q'};
            s.push_back(pc[move_flags(m) & 3U]);
        }
        return s;
    }

    Move parse_uci_move(const std::string& s) const {
        if (s.size() < 4) return MOVE_NONE;
        int ff = s[0] - 'a', fr = s[1] - '1', tf = s[2] - 'a', tr = s[3] - '1';
        if (ff < 0 || ff > 7 || fr < 0 || fr > 7 || tf < 0 || tf > 7 || tr < 0 || tr > 7) return MOVE_NONE;
        int from = fr * 8 + ff, to = tr * 8 + tf;
        int want_promo = -1;
        if (s.size() >= 5) {
            char pc = s[4];
            if (pc == 'n' || pc == 'N') want_promo = KNIGHT;
            else if (pc == 'b' || pc == 'B') want_promo = BISHOP;
            else if (pc == 'r' || pc == 'R') want_promo = ROOK;
            else if (pc == 'q' || pc == 'Q') want_promo = QUEEN;
        }
        Move list[MAX_MOVES];
        int n = generate_moves<false>(list);
        for (int i = 0; i < n; ++i) {
            if (move_from(list[i]) == from && move_to(list[i]) == to) {
                if (want_promo == -1 && !is_promo(list[i])) return list[i];
                if (want_promo != -1 && is_promo(list[i]) && promo_piece_type(list[i]) == want_promo) return list[i];
            }
        }
        return MOVE_NONE;
    }
};

// -----------------------------------------------------------------------------
// Lockless 4-Way Set-Associative Transposition Table (with tt_pv bit)
// -----------------------------------------------------------------------------
enum TTBound : uint8_t { TT_NONE = 0, TT_EXACT = 1, TT_LOWER = 2, TT_UPPER = 3 };

struct TTSlot {
    std::atomic<U64> key_xor{0};
    std::atomic<U64> data{0};
};

struct alignas(64) TTBucket {
    TTSlot slots[4];
};

struct TranspositionTable {
    std::vector<TTBucket> table;
    size_t mask = 0;
    uint8_t generation = 0;

    void resize_mb(int mb) {
        mb = std::clamp(mb, 1, 1024);
        size_t bytes = static_cast<size_t>(mb) * 1024ULL * 1024ULL;
        size_t count = 1;
        while ((count << 1) * sizeof(TTBucket) <= bytes) count <<= 1;
        table = std::vector<TTBucket>(count);
        mask = count - 1;
        clear();
    }

    void clear() {
        for (auto& b : table) {
            for (int i = 0; i < 4; ++i) {
                b.slots[i].key_xor.store(0, std::memory_order_relaxed);
                b.slots[i].data.store(0, std::memory_order_relaxed);
            }
        }
        generation = 0;
    }

    void new_search() {
        generation = (generation + 1) & 31;
    }

    inline void prefetch(U64 hash) const {
        __builtin_prefetch(&table[hash & mask], 0, 1);
    }

    static inline U64 pack_data(Move m, int16_t score, int16_t eval, uint8_t depth,
                                uint8_t bound, bool tt_pv, uint8_t gen) {
        U64 d = static_cast<U64>(m & 0xFFFFU);
        d |= static_cast<U64>(static_cast<uint16_t>(score)) << 16;
        d |= static_cast<U64>(static_cast<uint16_t>(eval)) << 32;
        d |= static_cast<U64>(depth) << 48;
        uint8_t meta = static_cast<uint8_t>((bound & 3U) | (tt_pv ? 4U : 0U) | ((gen & 31U) << 3));
        d |= static_cast<U64>(meta) << 56;
        return d;
    }

    inline bool probe(U64 hash, Move& m, int& score, int& eval, int& depth,
                      uint8_t& bound, bool& tt_pv, int ply) const {
        const TTBucket& b = table[hash & mask];
        for (int i = 0; i < 4; ++i) {
            U64 d = b.slots[i].data.load(std::memory_order_relaxed);
            U64 k = b.slots[i].key_xor.load(std::memory_order_relaxed);
            if ((k ^ d) == hash && d != 0) {
                m = static_cast<Move>(d & 0xFFFFU);
                int s = static_cast<int16_t>((d >> 16) & 0xFFFFU);
                if (s > MATE_BOUND) s -= ply;
                else if (s < -MATE_BOUND) s += ply;
                score = s;
                eval = static_cast<int16_t>((d >> 32) & 0xFFFFU);
                depth = static_cast<int>((d >> 48) & 0xFFU);
                uint8_t meta = static_cast<uint8_t>((d >> 56) & 0xFFU);
                bound = meta & 3U;
                tt_pv = (meta & 4U) != 0;
                return true;
            }
        }
        return false;
    }

    inline void store(U64 hash, Move m, int score, int eval, int depth,
                      uint8_t bound, bool tt_pv, int ply) {
        TTBucket& b = table[hash & mask];
        int replace_idx = 0;
        int worst_prio = 1000000;
        U64 same_old_d = 0;
        bool found_same = false;

        bool has_empty = false;
        int empty_idx = -1;
        for (int i = 0; i < 4; ++i) {
            U64 d = b.slots[i].data.load(std::memory_order_relaxed);
            U64 k = b.slots[i].key_xor.load(std::memory_order_relaxed);
            if (d == 0) {
                if (empty_idx < 0) empty_idx = i;
                continue;
            }
            if ((k ^ d) == hash) {
                replace_idx = i;
                same_old_d = d;
                found_same = true;
                break;
            }
            int od = static_cast<int>((d >> 48) & 0xFFU);
            uint8_t og = static_cast<uint8_t>((d >> 59) & 31U);
            int age = static_cast<int>((generation - og) & 31U);
            int prio = od - age * 6;
            if (prio < worst_prio) {
                worst_prio = prio;
                replace_idx = i;
            }
        }
        if (!found_same && empty_idx >= 0) {
            replace_idx = empty_idx;
            has_empty = true;
        }

        if (found_same) {
            int old_depth = static_cast<int>((same_old_d >> 48) & 0xFFU);
            uint8_t old_gen = static_cast<uint8_t>((same_old_d >> 59) & 31U);
            if (old_gen == generation && ((depth == 0 && (old_depth > 0 || bound == TT_UPPER)) || (bound != TT_EXACT && depth + 2 < old_depth))) {
                return;
            }
            if (m == MOVE_NONE) {
                m = static_cast<Move>(same_old_d & 0xFFFFU);
            }
            if ((same_old_d >> 58) & 1ULL) tt_pv = true;
        } else if (!has_empty && depth == 0 && worst_prio > 0) {
            return;
        }

        int s = score;
        if (s > MATE_BOUND) s += ply;
        else if (s < -MATE_BOUND) s -= ply;

        int16_t clamped_eval = (eval == EVAL_NONE) ? EVAL_NONE
                                                   : static_cast<int16_t>(std::clamp(eval, -30000, 30000));
        U64 new_d = pack_data(m, static_cast<int16_t>(s), clamped_eval,
                              static_cast<uint8_t>(std::clamp(depth, 0, 255)), bound, tt_pv, generation);
        b.slots[replace_idx].data.store(new_d, std::memory_order_relaxed);
        b.slots[replace_idx].key_xor.store(hash ^ new_d, std::memory_order_relaxed);
    }
};

static TranspositionTable TT;

// -----------------------------------------------------------------------------
// Search Engine V5 (Pure Net Evaluation + Staged MoveGen + Modern PVS + Lazy SMP)
// -----------------------------------------------------------------------------
struct SearchLimits {
    int max_depth = 64;
    U64 max_nodes = 0;
    int64_t soft_ms = 0;
    int64_t hard_ms = 0;
    bool use_time = false;
    bool is_movetime = false;
};

static int LMR_FP[64][64];

static void init_lmr() {
    for (int d = 1; d < 64; ++d) {
        for (int m = 1; m < 64; ++m) {
            LMR_FP[d][m] = static_cast<int>(1024.0 * (0.75 + std::log(static_cast<double>(d)) * std::log(static_cast<double>(m)) / 2.22));
        }
    }
}

struct alignas(64) SearchWorker {
    int thread_id = 0;
    Board pos;
    U64 nodes = 0;
    std::atomic<U64> shared_nodes{0};
    std::atomic<int> active_depth{0};
    int seldepth = 0;
    int root_depth = 1;
    Move best_move = MOVE_NONE;
    int best_score = 0;
    int completed_depth = 0;

    Move killers[MAX_PLY][2]{};
    Move countermove[12][64]{};
    int16_t history[2][64][64]{};
    int16_t low_ply_hist[4][64][64]{};
    int16_t pawn_hist[512][12][64]{};
    int16_t cap_hist[12][64][6]{};
    // Compact L2-resident 1/2/4/6-ply continuation history: [prev_piece][prev_to][piece_type][to]
    int16_t cont_hist[12][64][6][64]{};

    // Multi-table Search Evaluation Correction History (100% pure search; never touches evaluate())
    static constexpr int CORR_SIZE = 16384;
    static constexpr int CORR_MASK = CORR_SIZE - 1;
    static constexpr int CORR_MAX = 16384;
    int16_t pawn_corr[2][CORR_SIZE]{};
    int16_t nonpawn_corr[2][2][CORR_SIZE]{};
    int16_t minor_corr[2][CORR_SIZE]{};
    int16_t major_corr[2][CORR_SIZE]{};
    int16_t cont_corr[2][12][64]{};
    int16_t cont_corr2[2][12][64]{};
    int16_t cont_pair_corr[2][CORR_SIZE]{};

    int static_eval_stack[MAX_PLY + 4]{};
    int prev_piece_stack[MAX_PLY + 4]{};
    int prev_to_stack[MAX_PLY + 4]{};
    Move prev_move_stack[MAX_PLY + 4]{};
    uint8_t prev_quiet_stack[MAX_PLY + 4]{};
    uint8_t double_ext_stack[MAX_PLY + 4]{};
    uint8_t cutoff_cnt_stack[MAX_PLY + 4]{};

    struct RootMove { Move m = MOVE_NONE; U64 nodes = 0; };
    RootMove root_moves[MAX_MOVES]{};
    int root_move_cnt = 0;
    U64 root_nodes[64][64]{};

    Move pv[MAX_PLY + 1][MAX_PLY + 1]{};
    int pv_len[MAX_PLY + 1]{};

    std::atomic<bool>* stop_flag = nullptr;
    std::chrono::steady_clock::time_point start_time;
    SearchLimits limits;
    bool aborted = false;

    void clear_heuristics() {
        std::memset(killers, 0, sizeof(killers));
        std::memset(countermove, 0, sizeof(countermove));
        std::memset(history, 0, sizeof(history));
        std::memset(low_ply_hist, 0, sizeof(low_ply_hist));
        std::memset(pawn_hist, 0, sizeof(pawn_hist));
        std::memset(cap_hist, 0, sizeof(cap_hist));
        std::memset(cont_hist, 0, sizeof(cont_hist));
        std::memset(pawn_corr, 0, sizeof(pawn_corr));
        std::memset(nonpawn_corr, 0, sizeof(nonpawn_corr));
        std::memset(minor_corr, 0, sizeof(minor_corr));
        std::memset(major_corr, 0, sizeof(major_corr));
        std::memset(cont_corr, 0, sizeof(cont_corr));
        std::memset(cont_corr2, 0, sizeof(cont_corr2));
        std::memset(cont_pair_corr, 0, sizeof(cont_pair_corr));
    }

    void age_heuristics() {
        std::memset(killers, 0, sizeof(killers));
        for (int c = 0; c < 2; ++c)
            for (int f = 0; f < 64; ++f)
                for (int t = 0; t < 64; ++t)
                    history[c][f][t] = static_cast<int16_t>(history[c][f][t] / 2);
        for (int p = 0; p < 12; ++p)
            for (int t = 0; t < 64; ++t)
                for (int v = 0; v < 6; ++v)
                    cap_hist[p][t][v] = static_cast<int16_t>(cap_hist[p][t][v] / 2);
        int16_t* lp = &low_ply_hist[0][0][0];
        for (int i = 0; i < 4 * 64 * 64; ++i) lp[i] = static_cast<int16_t>(lp[i] / 2);
        int16_t* ph = &pawn_hist[0][0][0];
        for (int i = 0; i < 512 * 12 * 64; ++i) ph[i] = static_cast<int16_t>(ph[i] / 2);
        int16_t* ch = &cont_hist[0][0][0][0];
        constexpr int CH_N = 12 * 64 * 6 * 64;
        for (int i = 0; i < CH_N; ++i) ch[i] = static_cast<int16_t>(ch[i] / 2);
        auto age_corr = [](int16_t* p, int n) {
            for (int i = 0; i < n; ++i) p[i] = static_cast<int16_t>((p[i] * 7) / 8);
        };
        age_corr(&pawn_corr[0][0], 2 * CORR_SIZE);
        age_corr(&nonpawn_corr[0][0][0], 4 * CORR_SIZE);
        age_corr(&minor_corr[0][0], 2 * CORR_SIZE);
        age_corr(&major_corr[0][0], 2 * CORR_SIZE);
        age_corr(&cont_corr[0][0][0], 2 * 12 * 64);
        age_corr(&cont_corr2[0][0][0], 2 * 12 * 64);
        age_corr(&cont_pair_corr[0][0], 2 * CORR_SIZE);
    }

    inline bool should_stop() {
        if (stop_flag->load(std::memory_order_relaxed)) {
            aborted = true;
            return true;
        }
        const U64 check_mask = (limits.use_time && limits.hard_ms < 300) ? 1023ULL : 2047ULL;
        if ((nodes & check_mask) == 0) {
            if ((nodes & 4095ULL) == 0) shared_nodes.store(nodes, std::memory_order_relaxed);
            if (limits.max_nodes > 0 && nodes >= limits.max_nodes) {
                if (thread_id == 0) stop_flag->store(true, std::memory_order_relaxed);
                aborted = true;
                return true;
            }
            if (limits.use_time && thread_id == 0) {
                auto now = std::chrono::steady_clock::now();
                int64_t elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(now - start_time).count();
                if (elapsed >= limits.hard_ms) {
                    stop_flag->store(true, std::memory_order_relaxed);
                    aborted = true;
                    return true;
                }
            }
        }
        return false;
    }

    static inline void update_hist_entry(int16_t& entry, int bonus) {
        int cur = entry;
        int delta = bonus - cur * std::abs(bonus) / 16384;
        entry = static_cast<int16_t>(std::clamp(cur + delta, -16384, 16384));
    }

    static inline void update_corr_entry(int16_t& entry, int bonus) {
        int cur = entry;
        int delta = bonus - cur * std::abs(bonus) / CORR_MAX;
        entry = static_cast<int16_t>(std::clamp(cur + delta, -CORR_MAX, CORR_MAX));
    }

    inline uint32_t cont_pair_idx(int ply) const {
        uint32_t k1 = static_cast<uint32_t>(prev_piece_stack[ply] * 64 + prev_to_stack[ply]);
        uint32_t k2 = static_cast<uint32_t>(prev_piece_stack[ply - 1] * 64 + prev_to_stack[ply - 1]);
        uint32_t h = (k1 * 2654435761U) ^ (k2 * 2246822519U);
        return (h ^ (h >> 14)) & CORR_MASK;
    }

    inline int corr_adjustment(int ply) const {
        const int c = pos.stm;
        int sum = 0;
        sum += pawn_corr[c][pos.pawn_hash & CORR_MASK] * 116;
        sum += nonpawn_corr[c][WHITE][pos.nonpawn_hash[WHITE] & CORR_MASK] * 84;
        sum += nonpawn_corr[c][BLACK][pos.nonpawn_hash[BLACK] & CORR_MASK] * 84;
        sum += minor_corr[c][pos.minor_hash & CORR_MASK] * 60;
        sum += major_corr[c][pos.major_hash & CORR_MASK] * 52;
        if (ply >= 1 && prev_piece_stack[ply] != NO_PIECE) {
            sum += cont_corr[c][prev_piece_stack[ply]][prev_to_stack[ply]] * 48;
            if (ply >= 2 && prev_piece_stack[ply - 1] != NO_PIECE) {
                sum += cont_corr2[c][prev_piece_stack[ply - 1]][prev_to_stack[ply - 1]] * 40;
                sum += cont_pair_corr[c][cont_pair_idx(ply)] * 52;
            }
        }
        return sum / 16384;
    }

    inline int correct_eval(int raw_eval, int ply) const {
        return std::clamp(raw_eval + corr_adjustment(ply), -MATE_BOUND + 1, MATE_BOUND - 1);
    }

    inline void update_corr_hist(int diff, int depth, int ply) {
        const int c = pos.stm;
        int err = std::clamp(diff, -400, 400);
        int bonus = std::clamp(err * std::min(depth + 1, 16) * 2, -2560, 2560);
        update_corr_entry(pawn_corr[c][pos.pawn_hash & CORR_MASK], bonus);
        update_corr_entry(nonpawn_corr[c][WHITE][pos.nonpawn_hash[WHITE] & CORR_MASK], (bonus * 3) / 4);
        update_corr_entry(nonpawn_corr[c][BLACK][pos.nonpawn_hash[BLACK] & CORR_MASK], (bonus * 3) / 4);
        update_corr_entry(minor_corr[c][pos.minor_hash & CORR_MASK], (bonus * 3) / 4);
        update_corr_entry(major_corr[c][pos.major_hash & CORR_MASK], (bonus * 3) / 4);
        if (ply >= 1 && prev_piece_stack[ply] != NO_PIECE) {
            update_corr_entry(cont_corr[c][prev_piece_stack[ply]][prev_to_stack[ply]], (bonus * 2) / 3);
            if (ply >= 2 && prev_piece_stack[ply - 1] != NO_PIECE) {
                update_corr_entry(cont_corr2[c][prev_piece_stack[ply - 1]][prev_to_stack[ply - 1]], bonus / 2);
                update_corr_entry(cont_pair_corr[c][cont_pair_idx(ply)], (bonus * 2) / 3);
            }
        }
    }

    inline uint32_t pawn_hist_idx() const {
        return static_cast<uint32_t>(
            ((pos.bb[WP] * 0x9E3779B97F4A7C15ULL) ^ (pos.bb[BP] * 0xBF58476D1CE4E5B9ULL)) >> 55
        ) % 512U;
    }

    inline int get_quiet_history(int color, Move m, int p, int ply) const {
        int f = move_from(m), t = move_to(m);
        int pt = piece_type(p);
        int h = history[color][f][t] + pawn_hist[pawn_hist_idx()][p][t];
        if (ply < 4) h += low_ply_hist[ply][f][t] * 2;
        if (ply >= 1 && prev_piece_stack[ply] != NO_PIECE) {
            h += cont_hist[prev_piece_stack[ply]][prev_to_stack[ply]][pt][t];
        }
        if (ply >= 2 && prev_piece_stack[ply - 1] != NO_PIECE) {
            h += cont_hist[prev_piece_stack[ply - 1]][prev_to_stack[ply - 1]][pt][t];
        }
        if (ply >= 4 && prev_piece_stack[ply - 3] != NO_PIECE) {
            h += cont_hist[prev_piece_stack[ply - 3]][prev_to_stack[ply - 3]][pt][t] / 2;
        }
        if (ply >= 6 && prev_piece_stack[ply - 5] != NO_PIECE) {
            h += cont_hist[prev_piece_stack[ply - 5]][prev_to_stack[ply - 5]][pt][t] / 3;
        }
        return h;
    }

    inline void update_quiet_history(int color, Move m, int p, int ply, int bonus) {
        int f = move_from(m), t = move_to(m);
        int pt = piece_type(p);
        update_hist_entry(history[color][f][t], bonus);
        update_hist_entry(pawn_hist[pawn_hist_idx()][p][t], bonus);
        if (ply < 4) update_hist_entry(low_ply_hist[ply][f][t], bonus);
        if (ply >= 1 && prev_piece_stack[ply] != NO_PIECE) {
            update_hist_entry(cont_hist[prev_piece_stack[ply]][prev_to_stack[ply]][pt][t], bonus);
        }
        if (ply >= 2 && prev_piece_stack[ply - 1] != NO_PIECE) {
            update_hist_entry(cont_hist[prev_piece_stack[ply - 1]][prev_to_stack[ply - 1]][pt][t], bonus);
        }
        if (ply >= 4 && prev_piece_stack[ply - 3] != NO_PIECE) {
            update_hist_entry(cont_hist[prev_piece_stack[ply - 3]][prev_to_stack[ply - 3]][pt][t], bonus / 2);
        }
        if (ply >= 6 && prev_piece_stack[ply - 5] != NO_PIECE) {
            update_hist_entry(cont_hist[prev_piece_stack[ply - 5]][prev_to_stack[ply - 5]][pt][t], bonus / 3);
        }
    }

    inline int cap_victim_pt(Move m) const {
        if (move_flags(m) == MF_EP) return PAWN;
        int cp = pos.piece[move_to(m)];
        return cp != NO_PIECE ? piece_type(cp) : PAWN;
    }

    int score_move_initial(Move m, int ply) const {
        int f = move_from(m), t = move_to(m);
        int p = pos.piece[f];
        if (is_capture(m) || is_promo(m)) {
            int victim_pt = cap_victim_pt(m);
            int victim = (is_capture(m) ? NET.see_val[victim_pt] : 0);
            if (is_promo(m)) victim += NET.see_val[promo_piece_type(m)] - NET.see_val[PAWN];
            int attacker = NET.see_val[piece_type(p)];
            int ch = cap_hist[p][t][victim_pt];
            return 2000000 + victim * 16 - attacker + ch;
        }
        if (m == killers[ply][0]) return 900000;
        if (m == killers[ply][1]) return 890000;
        if (ply >= 1 && prev_piece_stack[ply] != NO_PIECE &&
            m == countermove[prev_piece_stack[ply]][prev_to_stack[ply]]) {
            return 880000;
        }
        return get_quiet_history(pos.stm, m, p, ply);
    }

    static inline void pick_next_move(Move* moves, int* scores, int n, int start) {
        int best_i = start;
        int best_s = scores[start];
        for (int i = start + 1; i < n; ++i) {
            if (scores[i] > best_s) {
                best_s = scores[i];
                best_i = i;
            }
        }
        if (best_i != start) {
            std::swap(moves[start], moves[best_i]);
            std::swap(scores[start], scores[best_i]);
        }
    }

    int qsearch(int alpha, int beta, int ply, int qply, bool in_chk) {
        ++nodes;
        if (ply > seldepth) seldepth = ply;
        if (should_stop()) return 0;

        if (pos.halfmove >= 100 || pos.is_repetition(ply) || pos.is_insufficient_material()) {
            return 0;
        }
        if (ply >= MAX_PLY - 1) {
            return pos.evaluate();
        }

        const bool is_pv = (beta - alpha > 1);

        Move tt_move = MOVE_NONE;
        int tt_score = 0, tt_eval = EVAL_NONE, tt_depth = -1;
        uint8_t tt_bound = TT_NONE;
        bool tt_was_pv = false;
        bool tt_hit = TT.probe(pos.hash, tt_move, tt_score, tt_eval, tt_depth, tt_bound, tt_was_pv, ply);
        const bool tt_pv = is_pv || (tt_hit && tt_was_pv);

        if (!is_pv && tt_hit && pos.halfmove < 90) {
            if (tt_bound == TT_EXACT ||
                (tt_bound == TT_LOWER && tt_score >= beta) ||
                (tt_bound == TT_UPPER && tt_score <= alpha)) {
                return tt_score;
            }
        }

        const int orig_alpha = alpha;
        int best = -INF_SCORE;
        int raw_eval = EVAL_NONE;
        int stand_pat = -INF_SCORE;

        if (!in_chk) {
            raw_eval = (tt_hit && tt_eval != EVAL_NONE) ? tt_eval : pos.evaluate();
            stand_pat = correct_eval(raw_eval, ply);
            if (tt_hit && std::abs(tt_score) < MATE_BOUND) {
                if (tt_bound == TT_EXACT ||
                    (tt_bound == TT_LOWER && tt_score > stand_pat) ||
                    (tt_bound == TT_UPPER && tt_score < stand_pat)) {
                    stand_pat = tt_score;
                }
            }
            if (stand_pat >= beta) return stand_pat;
            if (stand_pat > alpha) alpha = stand_pat;
            best = stand_pat;
        }

        Move moves[MAX_MOVES];
        int scores[MAX_MOVES];
        int n = in_chk ? pos.generate_moves<false>(moves) : pos.generate_moves<true>(moves);




        for (int i = 0; i < n; ++i) {
            Move m = moves[i];
            if (m == tt_move) {
                scores[i] = 2000000;
            } else if (is_capture(m) || is_promo(m)) {
                int f = move_from(m), t = move_to(m);
                int p = pos.piece[f];
                int vpt = cap_victim_pt(m);
                int v = is_capture(m) ? NET.see_val[vpt] : 0;
                if (is_promo(m)) v += NET.see_val[promo_piece_type(m)];
                int a = NET.see_val[piece_type(p)];
                scores[i] = 100000 + v * 16 - a + cap_hist[p][t][vpt];
            } else if (!in_chk) {
                scores[i] = 50000; // qply==0 quiet check
            } else {
                scores[i] = history[pos.stm][move_from(m)][move_to(m)];
            }
        }

        int legal = 0;
        Move best_m = MOVE_NONE;
        for (int i = 0; i < n; ++i) {
            pick_next_move(moves, scores, n, i);
            Move m = moves[i];

            if (!in_chk) {
                if (is_capture(m) || is_promo(m)) {
                    if (!is_promo(m)) {
                        int gain = NET.see_val[cap_victim_pt(m)];
                        if (stand_pat + gain + 150 < alpha) continue;
                    }
                    if (!pos.see_ge(m, 0)) continue;
                } else {
                    // Quiet check at qply == 0: only try if non-losing SEE
                    if (!pos.see_ge(m, 0)) continue;
                }
            } else if (legal > 0 && best > -MATE_BOUND && !is_capture(m) && !is_promo(m)) {
                if (!pos.see_ge(m, -100)) continue;
            }

            UndoInfo u;
            if (!pos.make_move(m, u)) continue;
            TT.prefetch(pos.hash);
            ++legal;

            const bool child_chk = pos.in_check(pos.stm);
            int sc = -qsearch(-beta, -alpha, ply + 1, qply + 1, child_chk);
            pos.unmake_move(m, u);
            if (aborted) return 0;

            if (sc > best) {
                best = sc;
                best_m = m;
                if (sc > alpha) {
                    alpha = sc;
                    if (alpha >= beta) break;
                }
            }
        }

        if (in_chk && legal == 0) {
            return -MATE_SCORE + ply;
        }

        if (in_chk || best >= beta || best > orig_alpha || (qply == 0 && (!tt_hit || tt_eval == EVAL_NONE))) {
            uint8_t bound = (best >= beta) ? TT_LOWER : (best > orig_alpha ? TT_EXACT : TT_UPPER);
            TT.store(pos.hash, best_m, best, raw_eval, 0, bound, tt_pv, ply);
        }
        return best;
    }

    int alphabeta(int alpha, int beta, int depth, int ply, bool cutnode, bool in_chk,
                  bool do_null = true, Move excluded = MOVE_NONE) {
        pv_len[ply] = 0;
        if (ply > seldepth) seldepth = ply;
        if (should_stop()) return 0;

        const bool is_root = (ply == 0);
        const bool is_pv = (beta - alpha > 1);

        if (!is_root) {
            if (pos.halfmove >= 100 || pos.is_repetition(ply) || pos.is_insufficient_material()) {
                return 0;
            }
            alpha = std::max(alpha, -MATE_SCORE + ply);
            beta = std::min(beta, MATE_SCORE - ply - 1);
            if (alpha >= beta) return alpha;
        }

        if (ply >= MAX_PLY - 1) {
            return pos.evaluate();
        }

        if (in_chk && ply < root_depth * 2) ++depth; // Capped check extension

        if (depth <= 0) {
            return qsearch(alpha, beta, ply, 0, in_chk);
        }

        ++nodes;

        // Probe Transposition Table
        Move tt_move = MOVE_NONE;
        int tt_score = 0, tt_eval = EVAL_NONE, tt_depth = -1;
        uint8_t tt_bound = TT_NONE;
        bool tt_was_pv = false;
        bool tt_hit = (excluded == MOVE_NONE) &&
                      TT.probe(pos.hash, tt_move, tt_score, tt_eval, tt_depth, tt_bound, tt_was_pv, ply);
        const bool tt_pv = is_pv || (tt_hit && tt_was_pv);

        if (!is_pv && tt_hit && tt_depth >= depth && pos.halfmove < 90) {
            if (tt_bound == TT_EXACT ||
                (tt_bound == TT_LOWER && tt_score >= beta) ||
                (tt_bound == TT_UPPER && tt_score <= alpha)) {
                if (tt_bound == TT_LOWER && tt_score >= beta && depth >= 4 &&
                    tt_move != MOVE_NONE && !is_capture(tt_move) && !is_promo(tt_move) &&
                    pos.is_pseudo_legal(tt_move)) {
                    int tp = pos.piece[move_from(tt_move)];
                    update_quiet_history(pos.stm, tt_move, tp, ply, std::min(600, depth * 60));
                }
                return tt_score;
            }
        }

        // Static evaluation (100% Pure Net) + Search Correction History & TT refinement
        int raw_eval = EVAL_NONE;
        int corr_eval = -INF_SCORE;
        int eval = -INF_SCORE;
        int abs_corr = 0;
        if (!in_chk) {
            raw_eval = (tt_hit && tt_eval != EVAL_NONE) ? tt_eval : pos.evaluate();
            int cadj = corr_adjustment(ply);
            abs_corr = std::abs(cadj);
            corr_eval = std::clamp(raw_eval + cadj, -MATE_BOUND + 1, MATE_BOUND - 1);
            eval = corr_eval;
            if (tt_hit && std::abs(tt_score) < MATE_BOUND) {
                if (tt_bound == TT_EXACT ||
                    (tt_bound == TT_LOWER && tt_score > eval) ||
                    (tt_bound == TT_UPPER && tt_score < eval)) {
                    eval = tt_score;
                }
            }
        }
        static_eval_stack[ply] = in_chk ? -INF_SCORE : corr_eval;
        if (ply > 0) double_ext_stack[ply] = double_ext_stack[ply - 1];
        else double_ext_stack[0] = 0;
        cutoff_cnt_stack[ply + 1] = 0;

        bool improving = false;
        bool opp_worsening = false;
        if (!in_chk) {
            if (ply >= 2 && static_eval_stack[ply - 2] > -INF_SCORE / 2) {
                improving = (corr_eval > static_eval_stack[ply - 2]);
            } else if (ply >= 4 && static_eval_stack[ply - 4] > -INF_SCORE / 2) {
                improving = (corr_eval > static_eval_stack[ply - 4]);
            }
            if (ply >= 1 && static_eval_stack[ply - 1] > -INF_SCORE / 2) {
                opp_worsening = (corr_eval + static_eval_stack[ply - 1] > 0);
            }
            // Prior-move eval-gain quiet history update (pure move ordering!)
            if (ply >= 1 && prev_quiet_stack[ply] && static_eval_stack[ply - 1] > -INF_SCORE / 2) {
                int gain = -(corr_eval + static_eval_stack[ply - 1]);
                if (gain > 16 || gain < -16) {
                    Move pm = prev_move_stack[ply];
                    int hbonus = std::clamp(gain * 3, -320, 320);
                    update_hist_entry(history[pos.stm ^ 1][move_from(pm)][move_to(pm)], hbonus);
                }
            }
        }

        // Reverse Futility Pruning (Static Null Move Pruning — safe monotonic margin at d>=1)
        if (!is_pv && !in_chk && excluded == MOVE_NONE && depth <= 8 && std::abs(beta) < MATE_BOUND) {
            int margin = (improving ? 62 : 84) * depth - (opp_worsening ? 10 : 0) + (tt_pv ? 22 : 0) + abs_corr / 4;
            if (eval - margin >= beta) {
                return (eval + beta) / 2;
            }
        }

        // Razoring
        if (!is_pv && !in_chk && excluded == MOVE_NONE && depth <= 4 && eval + 210 + 160 * depth * depth < alpha) {
            int qsc = qsearch(alpha, beta, ply, 0, false);
            if (qsc < alpha) return qsc;
        }

        // Null Move Pruning (balanced R=3+d/3 + depth-safe TT_UPPER guard + verification at d>=12)
        bool mate_threat = false;
        bool tact_threat = false;
        if (!is_pv && !in_chk && do_null && excluded == MOVE_NONE && depth >= 3 && eval >= beta &&
            pos.has_non_pawn_material(pos.stm) && std::abs(beta) < MATE_BOUND) {
            int R = 3 + depth / 3 + std::min(3, (eval - beta) / 200);
            int nmp_depth = std::max(0, depth - R);
            if (!(tt_hit && tt_bound == TT_UPPER && tt_depth >= nmp_depth && tt_score < beta)) {
                UndoInfo u;
                pos.make_null_move(u);
                TT.prefetch(pos.hash);
                prev_piece_stack[ply + 1] = NO_PIECE;
                prev_to_stack[ply + 1] = 0;
                prev_move_stack[ply + 1] = MOVE_NONE;
                prev_quiet_stack[ply + 1] = 0;
                int sc = -alphabeta(-beta, -beta + 1, nmp_depth, ply + 1, !cutnode, false, false);
                pos.unmake_null_move(u);
                if (aborted) return 0;
                if (sc >= beta) {
                    if (sc >= MATE_BOUND) sc = beta;
                    if (depth < 12) return sc;
                    int v_sc = alphabeta(beta - 1, beta, nmp_depth, ply, false, false, false);
                    if (aborted) return 0;
                    if (v_sc >= beta) return sc;
                } else if (sc <= -MATE_BOUND) {
                    mate_threat = true;
                } else if (sc < beta - 250) {
                    tact_threat = true;
                }
            }
        }

        // ProbCut
        if (!is_pv && !in_chk && excluded == MOVE_NONE && depth >= 5 && std::abs(beta) < MATE_BOUND) {
            int pc_beta = std::min(MATE_BOUND - 1, beta + 185 - (improving ? 40 : 0));
            if (!(tt_hit && tt_depth >= depth - 3 && tt_score < pc_beta && (tt_bound == TT_UPPER || tt_bound == TT_EXACT))) {
                Move caps[MAX_MOVES];
                int cn = pos.generate_moves<true>(caps);
                int cscores[MAX_MOVES];
                for (int i = 0; i < cn; ++i) {
                    int vpt = cap_victim_pt(caps[i]);
                    int v = is_capture(caps[i]) ? NET.see_val[vpt] : 0;
                    if (is_promo(caps[i])) v += NET.see_val[promo_piece_type(caps[i])];
                    int pf = move_from(caps[i]), pt_to = move_to(caps[i]);
                    int pp = pos.piece[pf];
                    cscores[i] = v * 16 - NET.see_val[piece_type(pp)] + cap_hist[pp][pt_to][vpt];
                }
                int see_thresh = std::max(0, pc_beta - corr_eval);
                for (int i = 0; i < cn; ++i) {
                    pick_next_move(caps, cscores, cn, i);
                    Move m = caps[i];
                    if (!pos.see_ge(m, see_thresh)) continue;
                    int moved_p = pos.piece[move_from(m)];
                    UndoInfo u;
                    if (!pos.make_move(m, u)) continue;
                    TT.prefetch(pos.hash);
                    prev_piece_stack[ply + 1] = moved_p;
                    prev_to_stack[ply + 1] = move_to(m);
                    prev_move_stack[ply + 1] = m;
                    prev_quiet_stack[ply + 1] = 0;
                    bool child_chk = pos.in_check(pos.stm);
                    int sc = -qsearch(-pc_beta, -pc_beta + 1, ply + 1, 0, child_chk);
                    if (sc >= pc_beta && !aborted) {
                        sc = -alphabeta(-pc_beta, -pc_beta + 1, depth - 4, ply + 1, !cutnode, child_chk, true);
                    }
                    pos.unmake_move(m, u);
                    if (aborted) return 0;
                    if (sc >= pc_beta) {
                        TT.store(pos.hash, m, sc, raw_eval, depth - 3, TT_LOWER, tt_pv, ply);
                        return sc;
                    }
                }
            }
        }

        // Internal Iterative Reduction (IIR: missing TT move OR stale shallow TT in cutnode)
        if (excluded == MOVE_NONE) {
            if (depth >= 4 && tt_move == MOVE_NONE) {
                --depth;
                if (cutnode && depth >= 7) --depth;
            } else if (cutnode && depth >= 7 && tt_hit && tt_depth < depth - 3) {
                --depth;
            }
        }

        const bool tt_cap = (tt_move != MOVE_NONE) && (is_capture(tt_move) || is_promo(tt_move));
        const int orig_alpha = alpha;
        int best_sc = -INF_SCORE;
        Move best_m = MOVE_NONE;
        int legal = 0;

        Move quiets_tried[MAX_MOVES];
        int quiet_pieces[MAX_MOVES];
        int quiet_cnt = 0;

        Move caps_tried[MAX_MOVES];
        int cap_pieces[MAX_MOVES];
        int cap_victims[MAX_MOVES];
        int cap_cnt = 0;

        Move tried_tt = MOVE_NONE;

        // ---------------------------------------------------------------------
        // Stage 0: Try TT move BEFORE generating any moves (~70% cut-node bypass!)
        // ---------------------------------------------------------------------
        if (tt_move != MOVE_NONE && tt_move != excluded && pos.is_pseudo_legal(tt_move)) {
            Move m = tt_move;
            const bool quiet = !is_capture(m) && !is_promo(m);
            const int moved_p = pos.piece[move_from(m)];
            const int victim_pt = (!quiet) ? cap_victim_pt(m) : PAWN;

            int ext = 0;
            if (!is_root && excluded == MOVE_NONE && depth >= 6 &&
                tt_hit && tt_depth >= depth - 3 &&
                (tt_bound == TT_LOWER || tt_bound == TT_EXACT) &&
                std::abs(tt_score) < MATE_BOUND && ply < root_depth * 2) {
                int s_beta = std::max(-MATE_BOUND + 1, tt_score - (depth * 3) / 2);
                int s_depth = (depth - 1) / 2;
                int s_sc = alphabeta(s_beta - 1, s_beta, s_depth, ply, cutnode, in_chk, false, tt_move);
                if (aborted) return 0;
                if (s_sc < s_beta) {
                    ext = 1;
                    if (!is_pv && s_sc < s_beta - 48 && double_ext_stack[ply] < 6) {
                        ext = 2;
                        if (s_sc < s_beta - 140 && quiet) ext = 3;
                    }
                } else if (s_beta >= beta) {
                    return s_beta; // Multi-Cut
                } else if (tt_score >= beta) {
                    ext = -1; // Negative extension
                } else if (cutnode) {
                    ext = -2;
                }
            }
            if (ext == 0 && !is_root && piece_type(moved_p) == PAWN && ply < root_depth * 2) {
                int to_r = move_to(m) >> 3;
                if ((pos.stm == WHITE && to_r == 6) || (pos.stm == BLACK && to_r == 1)) ext = 1;
            }

            const U64 nodes_before = is_root ? nodes : 0;
            UndoInfo u;
            if (pos.make_move(m, u)) {
                tried_tt = m;
                TT.prefetch(pos.hash);
                ++legal;
                prev_piece_stack[ply + 1] = moved_p;
                prev_to_stack[ply + 1] = move_to(m);
                prev_move_stack[ply + 1] = m;
                prev_quiet_stack[ply + 1] = quiet ? 1 : 0;
                const uint8_t saved_dext = double_ext_stack[ply];
                if (ext >= 2) double_ext_stack[ply] = static_cast<uint8_t>(saved_dext + 1);
                const bool gives_check = pos.in_check(pos.stm);
                const int new_depth = depth - 1 + ext;

                int sc = -alphabeta(-beta, -alpha, new_depth, ply + 1, !is_pv && !cutnode, gives_check, true);
                double_ext_stack[ply] = saved_dext;
                pos.unmake_move(m, u);
                if (aborted) return 0;

                if (is_root) {
                    root_nodes[move_from(m)][move_to(m)] += (nodes - nodes_before);
                }

                best_sc = sc;
                best_m = m;
                if (sc > alpha) {
                    alpha = sc;
                    if (is_pv) {
                        pv[ply][0] = m;
                        std::memcpy(&pv[ply][1], &pv[ply + 1][0], pv_len[ply + 1] * sizeof(Move));
                        pv_len[ply] = pv_len[ply + 1] + 1;
                    }
                    if (alpha >= beta) {
                        int bonus = std::min(2400, 14 * depth * depth + 100 * depth - 60);
                        if (eval < alpha) bonus += 240;
                        if (sc > beta + 80) bonus += 160;
                        if (bonus < 60) bonus = 60;
                        if (quiet) {
                            if (m != killers[ply][0]) {
                                killers[ply][1] = killers[ply][0];
                                killers[ply][0] = m;
                            }
                            if (ply >= 1 && prev_piece_stack[ply] != NO_PIECE) {
                                countermove[prev_piece_stack[ply]][prev_to_stack[ply]] = m;
                            }
                            update_quiet_history(pos.stm, m, moved_p, ply, bonus);
                        } else {
                            update_hist_entry(cap_hist[moved_p][move_to(m)][victim_pt], bonus);
                        }
                        if (!is_root && depth >= 4 && ply >= 1 && prev_quiet_stack[ply] && legal == 1) {
                            Move pm = prev_move_stack[ply];
                            update_hist_entry(history[pos.stm ^ 1][move_from(pm)][move_to(pm)], -std::min(550, depth * 55));
                        }
                        if (ply >= 1 && cutoff_cnt_stack[ply - 1] < 250) ++cutoff_cnt_stack[ply - 1];
                        if (excluded == MOVE_NONE) {
                            if (!in_chk && quiet && best_sc > corr_eval && std::abs(best_sc) < MATE_BOUND) {
                                update_corr_hist(best_sc - corr_eval, depth, ply);
                            }
                            TT.store(pos.hash, best_m, best_sc, raw_eval, depth, TT_LOWER, tt_pv, ply);
                        }
                        return best_sc;
                    }
                }
                if (quiet) {
                    quiets_tried[quiet_cnt] = m;
                    quiet_pieces[quiet_cnt] = moved_p;
                    ++quiet_cnt;
                } else {
                    caps_tried[cap_cnt] = m;
                    cap_pieces[cap_cnt] = moved_p;
                    cap_victims[cap_cnt] = victim_pt;
                    ++cap_cnt;
                }
            }
        }

        // ---------------------------------------------------------------------
        // True 5-Stage Move Picker (Captures -> Killers/Counter -> Quiets -> Bad Caps)
        // + Precomputed Pin & Discovered-Check Bitboards for Fast Legality/Check
        // ---------------------------------------------------------------------
        const int own_ksq = (pos.stm == WHITE) ? pos.wk_sq : pos.bk_sq;
        const int enemy_ksq = (pos.stm == WHITE) ? pos.bk_sq : pos.wk_sq;
        const U64 pinned = in_chk ? ~0ULL : pos.slider_blockers(pos.stm ^ 1, own_ksq);
        const U64 dc_cand = pos.slider_blockers(pos.stm, enemy_ksq);
        const U64 enemy_pawn_att = (pos.stm == WHITE)
            ? (((pos.bb[BP] & ~0x0101010101010101ULL) >> 9) | ((pos.bb[BP] & ~0x8080808080808080ULL) >> 7))
            : (((pos.bb[WP] & ~0x0101010101010101ULL) << 7) | ((pos.bb[WP] & ~0x8080808080808080ULL) << 9));

        U64 chk_sq[6]{};
        chk_sq[PAWN]   = AT.pawn_att[pos.stm ^ 1][enemy_ksq];
        chk_sq[KNIGHT] = AT.knight[enemy_ksq];
        chk_sq[BISHOP] = AT.bishop_attacks(enemy_ksq, pos.occ_all);
        chk_sq[ROOK]   = AT.rook_attacks(enemy_ksq, pos.occ_all);
        chk_sq[QUEEN]  = chk_sq[BISHOP] | chk_sq[ROOK];

        Move moves[MAX_MOVES];
        int scores[MAX_MOVES];
        Move bad_caps[64];
        int bad_cap_scores[64];
        int bad_cap_cnt = 0;

        Move k0 = killers[ply][0];
        Move k1 = killers[ply][1];
        Move cm = (ply >= 1 && prev_piece_stack[ply] != NO_PIECE)
                      ? countermove[prev_piece_stack[ply]][prev_to_stack[ply]]
                      : MOVE_NONE;
        if (k0 == tried_tt || k0 == excluded) k0 = MOVE_NONE;
        if (k1 == tried_tt || k1 == excluded || k1 == k0) k1 = MOVE_NONE;
        if (cm == tried_tt || cm == excluded || cm == k0 || cm == k1) cm = MOVE_NONE;

        int stage = is_root ? 6 : (in_chk ? 5 : 1); // 1:good_caps, 2:killers/cm, 3:quiets, 4:bad_caps, 5:evasions, 6:root
        int cur_idx = 0, cur_n = 0;
        bool cutoff = false;

        while (!cutoff) {
            Move m = MOVE_NONE;
            int m_score = 0;

            if (stage == 1) {
                if (cur_idx == 0 && cur_n == 0) {
                    cur_n = pos.generate_moves<true>(moves);
                    for (int i = 0; i < cur_n; ++i) {
                        Move cmv = moves[i];
                        if (cmv == tried_tt || cmv == excluded) {
                            scores[i] = -10000000;
                        } else {
                            int f = move_from(cmv), t = move_to(cmv);
                            int p = pos.piece[f];
                            int vpt = cap_victim_pt(cmv);
                            int v = is_capture(cmv) ? NET.see_val[vpt] : 0;
                            if (is_promo(cmv)) v += NET.see_val[promo_piece_type(cmv)] - NET.see_val[PAWN];
                            scores[i] = 2000000 + v * 16 - NET.see_val[piece_type(p)] + cap_hist[p][t][vpt];
                        }
                    }
                }
                while (cur_idx < cur_n) {
                    pick_next_move(moves, scores, cur_n, cur_idx);
                    if (scores[cur_idx] <= -9000000) { cur_idx = cur_n; break; }
                    Move cand = moves[cur_idx];
                    int csc = scores[cur_idx++];
                    int ch_cand = cap_hist[pos.piece[move_from(cand)]][move_to(cand)][cap_victim_pt(cand)];
                    int see_thr_c = std::min(0, -ch_cand / 128);
                    if (!pos.see_ge(cand, see_thr_c)) {
                        if (bad_cap_cnt < 64) {
                            bad_caps[bad_cap_cnt] = cand;
                            bad_cap_scores[bad_cap_cnt] = csc;
                            ++bad_cap_cnt;
                        }
                        continue;
                    }
                    m = cand;
                    m_score = csc;
                    break;
                }
                if (m == MOVE_NONE) { stage = 2; cur_idx = 0; cur_n = 0; continue; }
            } else if (stage == 2) {
                Move kc[3] = {k0, k1, cm};
                int ks[3] = {900000, 890000, 880000};
                while (cur_idx < 3) {
                    Move cand = kc[cur_idx];
                    int csc = ks[cur_idx++];
                    if (cand != MOVE_NONE && !is_capture(cand) && !is_promo(cand) && pos.is_pseudo_legal(cand)) {
                        m = cand;
                        m_score = csc;
                        break;
                    }
                }
                if (m == MOVE_NONE) { stage = 3; cur_idx = 0; cur_n = 0; continue; }
            } else if (stage == 3) {
                if (cur_idx == 0 && cur_n == 0) {
                    const int opp = pos.stm ^ 1;
                    U64 enemy_minor_att = enemy_pawn_att;
                    {
                        U64 nb = pos.bb[make_piece(opp, KNIGHT)];
                        while (nb) enemy_minor_att |= AT.knight[pop_lsb(nb)];
                        U64 bb_b = pos.bb[make_piece(opp, BISHOP)];
                        while (bb_b) enemy_minor_att |= AT.bishop_attacks(pop_lsb(bb_b), pos.occ_all);
                    }
                    U64 enemy_rook_att = enemy_minor_att;
                    {
                        U64 rb = pos.bb[make_piece(opp, ROOK)];
                        while (rb) enemy_rook_att |= AT.rook_attacks(pop_lsb(rb), pos.occ_all);
                    }
                    cur_n = pos.generate_quiets(moves);
                    for (int i = 0; i < cur_n; ++i) {
                        Move qm = moves[i];
                        if (qm == tried_tt || qm == excluded || qm == k0 || qm == k1 || qm == cm) {
                            scores[i] = -10000000;
                        } else if (is_promo(qm)) {
                            scores[i] = 500000 + promo_piece_type(qm);
                        } else {
                            int qf = move_from(qm), qt = move_to(qm);
                            int qp = pos.piece[qf];
                            int qpt = piece_type(qp);
                            int qsc = get_quiet_history(pos.stm, qm, qp, ply);
                            if (qpt == KNIGHT || qpt == BISHOP) {
                                if (enemy_pawn_att & (1ULL << qf)) qsc += 2400;
                                if (enemy_pawn_att & (1ULL << qt)) qsc -= 2800;
                            } else if (qpt == ROOK) {
                                if (enemy_minor_att & (1ULL << qf)) qsc += 3200;
                                if (enemy_minor_att & (1ULL << qt)) qsc -= 3600;
                            } else if (qpt == QUEEN) {
                                if (enemy_rook_att & (1ULL << qf)) qsc += 4200;
                                if (enemy_rook_att & (1ULL << qt)) qsc -= 4800;
                            }
                            scores[i] = qsc;
                        }
                    }
                }
                if (cur_idx < cur_n) {
                    pick_next_move(moves, scores, cur_n, cur_idx);
                    if (scores[cur_idx] > -9000000) {
                        m = moves[cur_idx];
                        m_score = scores[cur_idx++];
                    } else {
                        cur_idx = cur_n;
                    }
                }
                if (m == MOVE_NONE) { stage = 4; cur_idx = 0; cur_n = bad_cap_cnt; continue; }
            } else if (stage == 4) {
                if (cur_idx < cur_n) {
                    pick_next_move(bad_caps, bad_cap_scores, cur_n, cur_idx);
                    m = bad_caps[cur_idx++];
                    m_score = -200000;
                } else {
                    break;
                }
            } else if (stage == 6) { // stage == 6: sorted root moves (+ helper non-PV diversity!)
                if (cur_idx == 0 && cur_n == 0) {
                    cur_n = root_move_cnt;
                    for (int i = 0; i < cur_n; ++i) {
                        Move rm = root_moves[i].m;
                        moves[i] = rm;
                        if (rm == tried_tt || rm == excluded) {
                            scores[i] = -10000000;
                        } else {
                            int sc_r = (cur_n - i) * 1000;
                            if (thread_id > 0 && root_depth >= 6 && i >= 1 && i < 6 && cur_n > 2) {
                                int span = std::min(5, cur_n - 1);
                                int rot = ((i - 1) + thread_id + root_depth) % span;
                                sc_r = (cur_n - 1 - rot) * 1000;
                            }
                            scores[i] = sc_r;
                        }
                    }
                }
                if (cur_idx < cur_n) {
                    pick_next_move(moves, scores, cur_n, cur_idx);
                    if (scores[cur_idx] > -9000000) { m = moves[cur_idx]; m_score = scores[cur_idx++]; }
                    else break;
                } else break;
            } else { // stage == 5: in_chk evasions
                if (cur_idx == 0 && cur_n == 0) {
                    cur_n = pos.generate_moves<false>(moves);
                    for (int i = 0; i < cur_n; ++i) {
                        if (moves[i] == tried_tt || moves[i] == excluded) scores[i] = -10000000;
                        else scores[i] = score_move_initial(moves[i], ply);
                    }
                }
                if (cur_idx < cur_n) {
                    pick_next_move(moves, scores, cur_n, cur_idx);
                    if (scores[cur_idx] > -9000000) {
                        m = moves[cur_idx];
                        m_score = scores[cur_idx++];
                    } else {
                        break;
                    }
                } else {
                    break;
                }
            }

            const bool quiet = !is_capture(m) && !is_promo(m);
            const int from_sq = move_from(m);
            const int to_sq = move_to(m);
            const uint32_t mflags = move_flags(m);
            const int moved_p = pos.piece[from_sq];
            const int moved_pt = is_promo(m) ? promo_piece_type(m) : piece_type(moved_p);
            const bool direct_chk = (chk_sq[moved_pt] & (1ULL << to_sq)) != 0;
            const bool fast_dc = (dc_cand & (1ULL << from_sq)) && !(AT.line_bb[from_sq][to_sq] & (1ULL << enemy_ksq));
            const bool likely_chk = direct_chk || fast_dc;
            const int q_hist = quiet ? (stage == 3 ? m_score : get_quiet_history(pos.stm, m, moved_p, ply)) : 0;
            const int victim_pt = (!quiet) ? cap_victim_pt(m) : PAWN;
            const int c_hist = (!quiet) ? cap_hist[moved_p][to_sq][victim_pt] : 0;

            int lmr_r = LMR_FP[std::min(depth, 63)][std::min(legal + 1, 63)] / 1024;
            int lmr_depth = std::max(0, depth - lmr_r);

            // Pruning on late moves at non-root / non-PV nodes (never prune checks!)
            if (!is_root && !likely_chk && legal > 0 && best_sc > -MATE_BOUND) {
                if (quiet) {
                    // Late Move Pruning (counts quiet moves only; never prunes killers/countermove!)
                    if (!is_pv && !in_chk && depth <= 8 && m != k0 && m != k1 && m != cm &&
                        quiet_cnt >= (3 + depth * depth) / (2 - (improving ? 1 : 0))) {
                        if (stage == 3) { stage = 4; cur_idx = 0; cur_n = bad_cap_cnt; }
                        continue;
                    }
                    // LMR-Depth Futility Pruning
                    if (!is_pv && !in_chk && lmr_depth <= 7 && eval + 115 + 85 * lmr_depth + abs_corr / 3 <= alpha) {
                        continue;
                    }
                    // LMR-Depth History Pruning
                    if (!is_pv && !in_chk && lmr_depth <= 5 && q_hist < -3200 * depth) {
                        continue;
                    }
                    // Quadratic Quiet SEE Pruning
                    if (!is_pv && !in_chk && lmr_depth <= 8 && !pos.see_ge(m, -24 * lmr_depth * lmr_depth)) {
                        continue;
                    }
                } else {
                    // Capture Futility Pruning & Bad Capture SEE Pruning
                    if (!is_pv && !in_chk && lmr_depth <= 4 && !is_promo(m) &&
                        eval + 160 + 95 * lmr_depth + NET.see_val[victim_pt] <= alpha) {
                        continue;
                    }
                    if (!is_pv && depth <= 8 && m_score < 0 && !pos.see_ge(m, -90 * depth)) {
                        continue;
                    }
                }
            }

            // Pawn-to-7th extension
            int ext = 0;
            if (!is_root && piece_type(moved_p) == PAWN && ply < root_depth * 2) {
                int to_r = to_sq >> 3;
                if ((pos.stm == WHITE && to_r == 6) || (pos.stm == BLACK && to_r == 1)) ext = 1;
            }

            const U64 nodes_before = is_root ? nodes : 0;
            const bool skip_chk_test = !in_chk && piece_type(moved_p) != KING &&
                                       mflags != MF_EP && !(pinned & (1ULL << from_sq));
            UndoInfo u;
            if (!pos.make_move(m, u, skip_chk_test)) continue;
            TT.prefetch(pos.hash);
            ++legal;

            prev_piece_stack[ply + 1] = moved_p;
            prev_to_stack[ply + 1] = to_sq;
            prev_move_stack[ply + 1] = m;
            prev_quiet_stack[ply + 1] = quiet ? 1 : 0;
            const bool gives_check = (mflags <= MF_DOUBLE_PUSH || mflags == MF_CAPTURE)
                                         ? (direct_chk || fast_dc)
                                         : pos.in_check(pos.stm);
            const int new_depth = depth - 1 + ext;

            int sc = 0;
            if (legal == 1) {
                sc = -alphabeta(-beta, -alpha, new_depth, ply + 1, !is_pv && !cutnode, gives_check, true);
            } else {
                int R = 0;
                if (depth >= 2 && legal >= (is_pv ? 3 : 2) && !in_chk && !gives_check) {
                    if (quiet || m_score < 0) {
                        int m_idx = quiet ? std::min(legal, 63) : std::min(legal, 16);
                        int r = LMR_FP[std::min(depth, 63)][m_idx];
                        if (tt_pv) r -= 1024;
                        if (is_pv) r -= 1024;
                        if (!improving) r += 768;
                        else if (opp_worsening) r -= 256;
                        if (mate_threat) r -= 1024;
                        else if (tact_threat) r -= 256;
                        if (cutnode) r += (tt_pv ? 768 : 1536);
                        if (tt_cap) r += 512;
                        if (cutoff_cnt_stack[ply] > 3) r += 1024;
                        if (!is_pv && cutnode && !tt_pv && eval > beta + 150) r += 512;
                        if (quiet) {
                            if (m == k0 || m == k1 || m == cm) r -= 1024;
                            r -= std::clamp(q_hist / 14, -2048, 2560);
                        } else {
                            r -= 512;
                            r -= std::clamp(c_hist / 5, -1024, 1024);
                        }
                        if (thread_id > 0 && ply >= 2) {
                            int m_div = (thread_id + ply) & 3;
                            if (m_div == 0) r -= 256;
                            else if (m_div == 1) r += 256;
                        }
                        R = std::clamp(r / 1024, 0, new_depth - 1);
                    } else if (!is_pv && legal >= 3 && !is_promo(m)) {
                        int r = LMR_FP[std::min(depth, 63)][std::min(legal, 63)] / 2;
                        r -= std::clamp(c_hist / 5, -1024, 1024);
                        if (cutnode) r += 1024;
                        if (!tt_pv) r += 512;
                        R = std::clamp(r / 1024, 0, new_depth - 1);
                    }
                } else if (gives_check && depth >= 4 && legal >= 4 && !is_pv && !in_chk &&
                           new_depth >= 2 && !pos.see_ge(m, 0)) {
                    R = 1;
                }

                // PVS null-window search
                sc = -alphabeta(-alpha - 1, -alpha, new_depth - R, ply + 1, true, gives_check, true);
                if (R > 0 && sc > alpha && !aborted) {
                    bool do_deeper = (ply < root_depth * 2 && best_sc > -MATE_BOUND && sc > best_sc + 42 + 2 * new_depth);
                    bool do_shallower = (sc < best_sc + new_depth);
                    int re_depth = std::max(0, new_depth + (do_deeper ? 1 : 0) - (do_shallower ? 1 : 0));
                    sc = -alphabeta(-alpha - 1, -alpha, re_depth, ply + 1, !cutnode, gives_check, true);
                }
                if (sc > alpha && sc < beta && !aborted) {
                    sc = -alphabeta(-beta, -alpha, new_depth, ply + 1, false, gives_check, true);
                }
            }

            pos.unmake_move(m, u);
            if (aborted) return 0;

            if (is_root) {
                root_nodes[from_sq][to_sq] += (nodes - nodes_before);
            }

            if (sc > best_sc) {
                best_sc = sc;
                best_m = m;

                if (sc > alpha) {
                    alpha = sc;
                    if (is_pv) {
                        pv[ply][0] = m;
                        std::memcpy(&pv[ply][1], &pv[ply + 1][0], pv_len[ply + 1] * sizeof(Move));
                        pv_len[ply] = pv_len[ply + 1] + 1;
                    }
                    if (alpha >= beta) {
                        int bonus = std::min(2400, 14 * depth * depth + 100 * depth - 60);
                        if (eval < alpha) bonus += 240;
                        if (sc > beta + 80) bonus += 160;
                        if (bonus < 60) bonus = 60;
                        if (quiet) {
                            if (m != killers[ply][0]) {
                                killers[ply][1] = killers[ply][0];
                                killers[ply][0] = m;
                            }
                            if (ply >= 1 && prev_piece_stack[ply] != NO_PIECE) {
                                countermove[prev_piece_stack[ply]][prev_to_stack[ply]] = m;
                            }
                            update_quiet_history(pos.stm, m, moved_p, ply, bonus);
                            for (int qi = 0; qi < quiet_cnt; ++qi) {
                                update_quiet_history(pos.stm, quiets_tried[qi], quiet_pieces[qi], ply, -bonus);
                            }
                        } else {
                            update_hist_entry(cap_hist[moved_p][to_sq][victim_pt], bonus);
                            for (int qi = 0; qi < quiet_cnt; ++qi) {
                                update_quiet_history(pos.stm, quiets_tried[qi], quiet_pieces[qi], ply, -bonus / 2);
                            }
                        }
                        for (int ci = 0; ci < cap_cnt; ++ci) {
                            update_hist_entry(cap_hist[cap_pieces[ci]][move_to(caps_tried[ci])][cap_victims[ci]], -bonus);
                        }
                        if (ply >= 1 && cutoff_cnt_stack[ply - 1] < 250) ++cutoff_cnt_stack[ply - 1];
                        cutoff = true;
                        break;
                    }
                }
            }

            if (quiet) {
                if (quiet_cnt < MAX_MOVES) {
                    quiets_tried[quiet_cnt] = m;
                    quiet_pieces[quiet_cnt] = moved_p;
                    ++quiet_cnt;
                }
            } else {
                if (cap_cnt < MAX_MOVES) {
                    caps_tried[cap_cnt] = m;
                    cap_pieces[cap_cnt] = moved_p;
                    cap_victims[cap_cnt] = victim_pt;
                    ++cap_cnt;
                }
            }
        }

        if (legal == 0) {
            if (excluded != MOVE_NONE) return alpha;
            return in_chk ? (-MATE_SCORE + ply) : 0;
        }

        if (!is_root && depth >= 4 && best_sc <= orig_alpha && ply >= 1 && prev_quiet_stack[ply]) {
            Move pm = prev_move_stack[ply];
            update_hist_entry(history[pos.stm ^ 1][move_from(pm)][move_to(pm)], std::min(450, depth * 45));
        }
        if (excluded == MOVE_NONE) {
            uint8_t bound = (best_sc <= orig_alpha) ? TT_UPPER : (best_sc >= beta ? TT_LOWER : TT_EXACT);
            if (!in_chk && std::abs(best_sc) < MATE_BOUND &&
                (bound == TT_UPPER || best_m == MOVE_NONE || (!is_capture(best_m) && !is_promo(best_m)))) {
                bool ok = (bound == TT_EXACT) ||
                          (bound == TT_LOWER && best_sc > corr_eval) ||
                          (bound == TT_UPPER && best_sc < corr_eval);
                if (ok) {
                    update_corr_hist(best_sc - corr_eval, depth, ply);
                }
            }
            TT.store(pos.hash, best_m, best_sc, raw_eval, depth, bound, tt_pv, ply);
        }
        return best_sc;
    }

    void run(const std::vector<SearchWorker*>* all_workers) {
        age_heuristics();
        aborted = false;
        nodes = 0;
        shared_nodes.store(0, std::memory_order_relaxed);
        active_depth.store(0, std::memory_order_relaxed);
        seldepth = 0;
        completed_depth = 0;
        best_move = MOVE_NONE;
        best_score = 0;
        std::memset(root_nodes, 0, sizeof(root_nodes));
        prev_piece_stack[0] = NO_PIECE;
        prev_to_stack[0] = 0;
        prev_move_stack[0] = MOVE_NONE;
        prev_quiet_stack[0] = 0;
        double_ext_stack[0] = 0;
        cutoff_cnt_stack[0] = 0;

        Move list[MAX_MOVES];
        int n = pos.generate_moves<false>(list);
        int legal_root_moves = 0;
        root_move_cnt = 0;
        for (int i = 0; i < n; ++i) {
            UndoInfo u;
            if (pos.make_move(list[i], u)) {
                pos.unmake_move(list[i], u);
                if (best_move == MOVE_NONE) best_move = list[i];
                int init_sc = score_move_initial(list[i], 0);
                root_moves[root_move_cnt++] = {list[i], static_cast<U64>(std::max(0, init_sc + 100000))};
                ++legal_root_moves;
            }
        }
        if (legal_root_moves == 0) return;
        std::stable_sort(root_moves, root_moves + root_move_cnt, [](const RootMove& a, const RootMove& b) {
            return a.nodes > b.nodes;
        });
        best_move = root_moves[0].m;

        int max_d = limits.max_depth;
        if (legal_root_moves == 1 && limits.use_time) {
            max_d = std::min(max_d, 4);
        }

        const bool root_in_chk = pos.in_check(pos.stm);
        int prev_score = 0;
        Move prev_best = MOVE_NONE;
        int stable_iters = 0;
        double instability = 0.0;

        bool skipped_prev = false;
        for (int d = 1; d <= max_d; ++d) {
            // Dynamic Lazy SMP depth distribution (capped at main_depth + 3, never skip 2 in a row!)
            if (thread_id > 0 && d >= 5 && !skipped_prev && all_workers && all_workers->size() > 1) {
                int main_d = (*all_workers)[0]->active_depth.load(std::memory_order_relaxed);
                int at_or_above = 0;
                for (const auto* w : *all_workers) {
                    if (w != this && w->active_depth.load(std::memory_order_relaxed) >= d) ++at_or_above;
                }
                int skip_thr = (thread_id & 1) ? 2 : 3;
                if (at_or_above >= skip_thr && d < main_d + 2) {
                    skipped_prev = true;
                    continue;
                }
            }
            skipped_prev = false;
            active_depth.store(d, std::memory_order_relaxed);

            root_depth = d;
            seldepth = 0;
            int sc = 0;
            if (d < 5 || std::abs(prev_score) >= MATE_BOUND) {
                sc = alphabeta(-INF_SCORE, INF_SCORE, d, 0, false, root_in_chk, true);
            } else {
                int delta = 14 + (thread_id & 3) * 4;
                int lo = std::max(-INF_SCORE, prev_score - delta);
                int hi = std::min(INF_SCORE, prev_score + delta);
                int fail_high_cnt = 0;
                while (true) {
                    int search_d = (d >= 7) ? std::max(1, d - std::min(fail_high_cnt, 2)) : d;
                    sc = alphabeta(lo, hi, search_d, 0, false, root_in_chk, true);
                    if (aborted) break;
                    if (sc <= lo) {
                        hi = (lo + hi) / 2;
                        lo = std::max(-INF_SCORE, lo - delta);
                        fail_high_cnt = 0;
                        delta = delta + delta / 2 + 10;
                    } else if (sc >= hi) {
                        if (pv_len[0] > 0 && pv[0][0] != MOVE_NONE) {
                            best_move = pv[0][0];
                            best_score = sc;
                        }
                        ++fail_high_cnt;
                        hi = std::min(INF_SCORE, hi + delta);
                        delta = delta + delta / 2 + 10;
                    } else {
                        break;
                    }
                    if (delta > 1500) { lo = -INF_SCORE; hi = INF_SCORE; }
                }
            }

            if (aborted) break;

            completed_depth = d;
            best_score = sc;
            if (pv_len[0] > 0 && pv[0][0] != MOVE_NONE) {
                best_move = pv[0][0];
            }
            for (int ri = 0; ri < root_move_cnt; ++ri) {
                Move rm = root_moves[ri].m;
                root_moves[ri].nodes = root_nodes[move_from(rm)][move_to(rm)];
            }
            std::stable_sort(root_moves, root_moves + root_move_cnt, [&](const RootMove& a, const RootMove& b) {
                if (a.m == best_move) return true;
                if (b.m == best_move) return false;
                return a.nodes > b.nodes;
            });

            if (thread_id == 0) {
                auto now = std::chrono::steady_clock::now();
                int64_t elapsed = std::max<int64_t>(1, std::chrono::duration_cast<std::chrono::milliseconds>(now - start_time).count());
                U64 total_nodes = 0;
                if (all_workers) {
                    for (const auto* w : *all_workers) total_nodes += (w == this ? nodes : w->shared_nodes.load(std::memory_order_relaxed));
                } else {
                    total_nodes = nodes;
                }
                U64 nps = total_nodes * 1000ULL / static_cast<U64>(elapsed);

                std::ostringstream oss;
                oss << "info depth " << d << " seldepth " << seldepth << " score ";
                if (sc > MATE_BOUND) {
                    oss << "mate " << ((MATE_SCORE - sc + 1) / 2);
                } else if (sc < -MATE_BOUND) {
                    oss << "mate " << -((MATE_SCORE + sc + 1) / 2);
                } else {
                    oss << "cp " << sc;
                }
                oss << " nodes " << total_nodes << " nps " << nps << " time " << elapsed << " pv";
                for (int i = 0; i < pv_len[0]; ++i) {
                    oss << ' ' << Board::move_to_uci(pv[0][i]);
                }
                std::cout << oss.str() << std::endl;

                instability *= 0.55;
                if (best_move == prev_best) {
                    ++stable_iters;
                } else {
                    stable_iters = 0;
                    if (d >= 5) instability += 1.0;
                }

                if (limits.use_time && !limits.is_movetime && d >= 4) {
                    if (root_move_cnt == 1) {
                        stop_flag->store(true, std::memory_order_relaxed);
                        break;
                    }
                    double scale = 1.0;
                    if (d >= 6 && best_move != MOVE_NONE && nodes > 0) {
                        double bm_frac = static_cast<double>(root_nodes[move_from(best_move)][move_to(best_move)]) /
                                         static_cast<double>(nodes);
                        scale *= std::clamp(1.48 - bm_frac, 0.50, 1.40);
                    }
                    scale *= std::clamp(0.84 + 0.34 * instability, 0.80, 1.55);
                    if (stable_iters >= 5) scale *= 0.82;
                    if (d >= 6 && sc < prev_score - 22) scale *= 1.32;
                    if (d >= 6 && sc < prev_score - 70) scale *= 1.28;
                    if (sc > MATE_BOUND && d >= (MATE_SCORE - sc) + 2) {
                        stop_flag->store(true, std::memory_order_relaxed);
                        break;
                    }
                    if (std::abs(sc) > MATE_BOUND) scale *= 0.38;

                    int64_t eff_soft = std::min(limits.hard_ms, static_cast<int64_t>(limits.soft_ms * scale));
                    if (elapsed >= eff_soft) {
                        stop_flag->store(true, std::memory_order_relaxed);
                        break;
                    }
                }
            }

            for (int ri = 0; ri < root_move_cnt; ++ri) {
                Move rm = root_moves[ri].m;
                root_nodes[move_from(rm)][move_to(rm)] >>= 1;
            }
            prev_score = sc;
            prev_best = best_move;
        }

        if (thread_id == 0) {
            stop_flag->store(true, std::memory_order_relaxed);
        }
    }
};

// -----------------------------------------------------------------------------
// Engine Coordinator & UCI Loop
// -----------------------------------------------------------------------------
class Engine {
public:
    static constexpr const char* STARTPOS = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

    std::unique_ptr<Board> root_pos;
    int num_threads = 1;
    int hash_mb = 256;

    std::vector<std::unique_ptr<SearchWorker>> workers;
    std::vector<SearchWorker*> pool_worker_ptrs;
    std::vector<std::thread> helper_pool;
    std::mutex pool_mtx;
    std::condition_variable pool_cv;
    std::condition_variable pool_done_cv;
    uint64_t pool_gen = 0;
    int pool_busy = 0;
    bool pool_quit = false;

    alignas(64) std::atomic<bool> stop_flag{false};
    alignas(64) std::atomic<bool> searching{false};
    std::thread search_coordinator;

    Engine() : root_pos(std::make_unique<Board>()) {
        TT.resize_mb(hash_mb);
        root_pos->set_fen(STARTPOS);
        ensure_workers(num_threads);
    }

    ~Engine() {
        stop_search();
        destroy_helper_pool();
    }

    void destroy_helper_pool() {
        if (!helper_pool.empty()) {
            {
                std::lock_guard<std::mutex> lk(pool_mtx);
                pool_quit = true;
            }
            pool_cv.notify_all();
            for (auto& th : helper_pool) {
                if (th.joinable()) th.join();
            }
            helper_pool.clear();
            pool_quit = false;
            pool_busy = 0;
        }
    }

    void ensure_workers(int n) {
        if (static_cast<int>(workers.size()) == n) return;
        destroy_helper_pool();
        workers.clear();
        workers.reserve(n);
        for (int i = 0; i < n; ++i) {
            auto w = std::make_unique<SearchWorker>();
            w->thread_id = i;
            w->clear_heuristics();
            workers.push_back(std::move(w));
        }
        for (int i = 1; i < n; ++i) {
            SearchWorker* w = workers[i].get();
            helper_pool.emplace_back([this, w]() {
                uint64_t seen_gen = 0;
                while (true) {
                    {
                        std::unique_lock<std::mutex> lk(pool_mtx);
                        pool_cv.wait(lk, [&]() { return pool_quit || pool_gen != seen_gen; });
                        if (pool_quit) return;
                        seen_gen = pool_gen;
                    }
                    w->run(&pool_worker_ptrs);
                    {
                        std::lock_guard<std::mutex> lk(pool_mtx);
                        if (--pool_busy == 0) pool_done_cv.notify_one();
                    }
                }
            });
        }
    }

    void clear_all_workers() {
        for (auto& w : workers) {
            w->clear_heuristics();
            w->pos.clear_finny();
        }
    }

    void stop_search() {
        stop_flag.store(true, std::memory_order_relaxed);
        if (search_coordinator.joinable()) {
            search_coordinator.join();
        }
        searching.store(false, std::memory_order_relaxed);
    }

    void start_search(const SearchLimits& lim) {
        stop_search();
        ensure_workers(num_threads);
        stop_flag.store(false, std::memory_order_relaxed);
        searching.store(true, std::memory_order_relaxed);

        int n_threads = num_threads;
        for (int i = 0; i < n_threads; ++i) {
            workers[i]->pos.copy_root_from(*root_pos);
        }

        search_coordinator = std::thread([this, n_threads, lim]() {
            TT.new_search();
            auto t0 = std::chrono::steady_clock::now();

            pool_worker_ptrs.clear();
            pool_worker_ptrs.reserve(n_threads);
            for (int i = 0; i < n_threads; ++i) {
                SearchWorker* w = workers[i].get();
                w->thread_id = i;
                w->stop_flag = &stop_flag;
                w->start_time = t0;
                w->limits = lim;
                w->active_depth.store(0, std::memory_order_relaxed);
                w->shared_nodes.store(0, std::memory_order_relaxed);
                pool_worker_ptrs.push_back(w);
            }

            if (n_threads > 1) {
                {
                    std::lock_guard<std::mutex> lk(pool_mtx);
                    pool_busy = n_threads - 1;
                    ++pool_gen;
                }
                pool_cv.notify_all();
            }

            workers[0]->run(&pool_worker_ptrs);
            stop_flag.store(true, std::memory_order_relaxed);

            if (n_threads > 1) {
                std::unique_lock<std::mutex> lk(pool_mtx);
                pool_done_cv.wait(lk, [&]() { return pool_busy == 0; });
            }

            // Depth-Weighted Consensus Best-Thread Voting for Lazy SMP (pool: [max_d - 1, max_d])
            SearchWorker* best_w = workers[0].get();
            if (n_threads > 1) {
                int max_d = 0;
                SearchWorker* mate_w = nullptr;
                for (int i = 0; i < n_threads; ++i) {
                    SearchWorker* wi = workers[i].get();
                    if (wi->completed_depth <= 0 || wi->best_move == MOVE_NONE) continue;
                    if (wi->completed_depth > max_d) max_d = wi->completed_depth;
                    if (wi->best_score > MATE_BOUND) {
                        if (!mate_w || wi->best_score > mate_w->best_score) mate_w = wi;
                    }
                }
                if (mate_w) {
                    best_w = mate_w;
                } else if (max_d > 0) {
                    int min_d = std::max(1, max_d - 1);
                    int min_sc = INF_SCORE;
                    for (int i = 0; i < n_threads; ++i) {
                        SearchWorker* wi = workers[i].get();
                        if (wi->completed_depth >= min_d && wi->best_move != MOVE_NONE && wi->best_score > -MATE_BOUND) {
                            min_sc = std::min(min_sc, wi->best_score);
                        }
                    }
                    if (min_sc == INF_SCORE) {
                        for (int i = 0; i < n_threads; ++i) {
                            SearchWorker* wi = workers[i].get();
                            if (wi->completed_depth >= min_d && wi->best_move != MOVE_NONE &&
                                wi->best_score > best_w->best_score) {
                                best_w = wi;
                            }
                        }
                    } else {
                        int64_t best_votes = -1;
                        for (int i = 0; i < n_threads; ++i) {
                            SearchWorker* wi = workers[i].get();
                            if (wi->completed_depth < min_d || wi->best_move == MOVE_NONE || wi->best_score <= -MATE_BOUND) continue;
                            int64_t votes = 0;
                            for (int j = 0; j < n_threads; ++j) {
                                SearchWorker* wj = workers[j].get();
                                if (wj->completed_depth >= min_d && wj->best_move == wi->best_move && wj->best_score > -MATE_BOUND) {
                                    int64_t dw = (wj->completed_depth == max_d) ? (wj->completed_depth * 2LL) : static_cast<int64_t>(wj->completed_depth);
                                    votes += static_cast<int64_t>(wj->best_score - min_sc + 14) * dw;
                                }
                            }
                            if (votes > best_votes ||
                                (votes == best_votes && (wi->completed_depth > best_w->completed_depth ||
                                                         (wi->completed_depth == best_w->completed_depth && wi->best_score > best_w->best_score)))) {
                                best_votes = votes;
                                best_w = wi;
                            }
                        }
                    }
                }
            }

            Move best = best_w->best_move != MOVE_NONE ? best_w->best_move : workers[0]->best_move;
            if (n_threads > 1 && best_w != workers[0].get() &&
                (best_w->completed_depth > workers[0]->completed_depth || best_w->best_move != workers[0]->best_move)) {
                auto now = std::chrono::steady_clock::now();
                int64_t elapsed = std::max<int64_t>(1, std::chrono::duration_cast<std::chrono::milliseconds>(now - t0).count());
                U64 total_nodes = 0;
                for (int i = 0; i < n_threads; ++i) total_nodes += workers[i]->nodes;
                U64 nps = total_nodes * 1000ULL / static_cast<U64>(elapsed);
                int sc = best_w->best_score;
                std::ostringstream oss;
                oss << "info depth " << best_w->completed_depth << " seldepth " << best_w->seldepth << " score ";
                if (sc > MATE_BOUND) oss << "mate " << ((MATE_SCORE - sc + 1) / 2);
                else if (sc < -MATE_BOUND) oss << "mate " << -((MATE_SCORE + sc + 1) / 2);
                else oss << "cp " << sc;
                oss << " nodes " << total_nodes << " nps " << nps << " time " << elapsed << " pv";
                if (best_w->pv_len[0] > 0 && best_w->pv[0][0] == best) {
                    for (int i = 0; i < best_w->pv_len[0]; ++i) oss << " " << Board::move_to_uci(best_w->pv[0][i]);
                } else {
                    oss << " " << Board::move_to_uci(best);
                }
                std::cout << oss.str() << std::endl;
            }
            std::cout << "bestmove " << Board::move_to_uci(best) << std::endl;
            searching.store(false, std::memory_order_relaxed);
        });
    }

    static U64 check_acc_perft(Board& b, int depth, U64& errs) {
        if (!b.verify_acc()) ++errs;
        if (depth == 0) return 1;
        Move list[MAX_MOVES];
        int n = b.generate_moves<false>(list);
        U64 nodes = 0;
        for (int i = 0; i < n; ++i) {
            if (!b.is_pseudo_legal(list[i])) ++errs;
            UndoInfo u;
            if (!b.make_move(list[i], u)) continue;
            nodes += check_acc_perft(b, depth - 1, errs);
            b.unmake_move(list[i], u);
            if (!b.verify_acc()) ++errs;
        }
        return nodes;
    }

    static U64 perft(Board& b, int depth) {
        if (depth == 0) return 1;
        Move list[MAX_MOVES];
        int n = b.generate_moves<false>(list);
        U64 nodes = 0;
        for (int i = 0; i < n; ++i) {
            UndoInfo u;
            if (!b.make_move(list[i], u)) continue;
            nodes += perft(b, depth - 1);
            b.unmake_move(list[i], u);
        }
        return nodes;
    }

    void handle_position(std::istringstream& iss) {
        std::string token;
        iss >> token;
        if (token == "startpos") {
            root_pos->set_fen(STARTPOS);
            iss >> token;
        } else if (token == "fen") {
            std::string fen;
            while (iss >> token && token != "moves") {
                if (!fen.empty()) fen += ' ';
                fen += token;
            }
            root_pos->set_fen(fen);
        }
        bool moved = false;
        if (token == "moves") {
            while (iss >> token) {
                Move m = root_pos->parse_uci_move(token);
                if (m != MOVE_NONE) {
                    root_pos->make_move_root(m);
                    moved = true;
                }
            }
        }
        if (moved) {
            root_pos->refresh_all_acc();
        }
    }

    void handle_go(std::istringstream& iss) {
        SearchLimits lim;
        int64_t wtime = -1, btime = -1, winc = 0, binc = 0, movetime = -1;
        int movestogo = 0;
        bool infinite = false;

        std::string tok;
        while (iss >> tok) {
            if (tok == "wtime") iss >> wtime;
            else if (tok == "btime") iss >> btime;
            else if (tok == "winc") iss >> winc;
            else if (tok == "binc") iss >> binc;
            else if (tok == "movestogo") iss >> movestogo;
            else if (tok == "movetime") iss >> movetime;
            else if (tok == "depth") iss >> lim.max_depth;
            else if (tok == "nodes") iss >> lim.max_nodes;
            else if (tok == "infinite") infinite = true;
            else if (tok == "perft") {
                int d = 1;
                iss >> d;
                auto t0 = std::chrono::steady_clock::now();
                U64 nodes = perft(*root_pos, d);
                auto t1 = std::chrono::steady_clock::now();
                int64_t ms = std::max<int64_t>(1, std::chrono::duration_cast<std::chrono::milliseconds>(t1 - t0).count());
                std::cout << "perft " << d << " nodes " << nodes << " time " << ms << "ms" << std::endl;
                return;
            }
        }

        if (infinite) {
            lim.use_time = false;
        } else if (movetime > 0) {
            lim.use_time = true;
            lim.is_movetime = true;
            int64_t safe = std::max<int64_t>(10, movetime - 25);
            lim.soft_ms = safe;
            lim.hard_ms = safe;
        } else {
            int64_t my_time = (root_pos->stm == WHITE) ? wtime : btime;
            int64_t my_inc = (root_pos->stm == WHITE) ? winc : binc;
            if (my_time >= 0) {
                lim.use_time = true;
                int64_t overhead = 25;
                int64_t avail = std::max<int64_t>(10, my_time - overhead);
                int ply_est = std::max(0, root_pos->hist_ply - 1);
                int mtg = movestogo > 0 ? std::min(movestogo, 40) : std::clamp(26 - ply_est / 15, 20, 26);
                int64_t soft = avail / mtg + (my_inc * 3) / 4;
                soft = std::clamp<int64_t>(soft, 10, std::max<int64_t>(10, avail / 3));
                int64_t hard = std::clamp<int64_t>(soft * 3, soft, std::max<int64_t>(10, avail / 2));
                if (my_time < 500) {
                    soft = std::min<int64_t>(soft, std::max<int64_t>(10, avail / 8));
                    hard = std::min<int64_t>(hard, std::max<int64_t>(15, avail / 4));
                }
                lim.soft_ms = soft;
                lim.hard_ms = hard;
            }
        }

        start_search(lim);
    }

    void handle_setoption(std::istringstream& iss) {
        std::string tok, name, value;
        bool reading_name = false, reading_value = false;
        while (iss >> tok) {
            if (tok == "name") { reading_name = true; reading_value = false; continue; }
            if (tok == "value") { reading_name = false; reading_value = true; continue; }
            if (reading_name) {
                if (!name.empty()) name += ' ';
                name += tok;
            } else if (reading_value) {
                if (!value.empty()) value += ' ';
                value += tok;
            }
        }
        std::string lname = name;
        std::transform(lname.begin(), lname.end(), lname.begin(), [](unsigned char c) { return std::tolower(c); });
        if (lname == "threads") {
            stop_search();
            num_threads = std::clamp(std::atoi(value.c_str()), 1, 8);
            ensure_workers(num_threads);
        } else if (lname == "hash") {
            stop_search();
            hash_mb = std::clamp(std::atoi(value.c_str()), 1, 1024);
            TT.resize_mb(hash_mb);
        }
    }

    void uci_loop() {
        std::string line;
        while (std::getline(std::cin, line)) {
            if (!line.empty() && line.back() == '\r') line.pop_back();
            std::istringstream iss(line);
            std::string cmd;
            if (!(iss >> cmd)) continue;

            if (cmd == "uci") {
                std::cout << "id name PureNetV21" << std::endl;
                std::cout << "id author PureNetV21" << std::endl;
                std::cout << "option name Hash type spin default 256 min 1 max 1024" << std::endl;
                std::cout << "option name Threads type spin default 1 min 1 max 8" << std::endl;
                std::cout << "uciok" << std::endl;
            } else if (cmd == "isready") {
                std::cout << "readyok" << std::endl;
            } else if (cmd == "ucinewgame") {
                stop_search();
                TT.clear();
                clear_all_workers();
                root_pos->set_fen(STARTPOS);
            } else if (cmd == "position") {
                stop_search();
                handle_position(iss);
            } else if (cmd == "go") {
                handle_go(iss);
            } else if (cmd == "stop") {
                stop_search();
            } else if (cmd == "setoption") {
                handle_setoption(iss);
            } else if (cmd == "checkacc") {
                int d = 3;
                iss >> d;
                U64 errs = 0;
                U64 nodes = check_acc_perft(*root_pos, d, errs);
                std::cout << "checkacc depth " << d << " nodes " << nodes << " errors " << errs << std::endl;
            } else if (cmd == "eval") {
                std::cout << "eval " << root_pos->evaluate() << std::endl;
            } else if (cmd == "quit") {
                stop_search();
                break;
            }
        }
    }
};

} // namespace chess

static std::string find_weights_path(const char* argv0) {
    {
        std::ifstream f("weights.npz", std::ios::binary);
        if (f) return "weights.npz";
    }
    if (argv0) {
        std::string s(argv0);
        size_t slash = s.find_last_of("/\\");
        if (slash != std::string::npos) {
            std::string candidate = s.substr(0, slash + 1) + "weights.npz";
            std::ifstream f(candidate, std::ios::binary);
            if (f) return candidate;
        }
    }
    return "weights.npz";
}

int main(int argc, char** argv) {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);

    chess::AT.init();
    chess::ZOB.init();
    chess::init_lmr();

    std::string wpath = find_weights_path(argc > 0 ? argv[0] : nullptr);
    if (!chess::NET.load(wpath)) {
        std::cerr << "Error: failed to load neural network weights from " << wpath << std::endl;
        return 1;
    }

    chess::Engine eng;
    eng.uci_loop();
    return 0;
}
