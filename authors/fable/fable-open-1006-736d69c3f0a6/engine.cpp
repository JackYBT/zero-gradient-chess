// Hand-set network chess program.
// Evaluation: ONLY the network in section "NETWORK" (768 raw piece-square inputs ->
// one sparse hidden layer of clipped-linear units -> two linear heads blended by a
// phase gate).  Every weight is written by hand or produced by a formula chosen by hand.
// Search: alpha-beta (PVS) with shared hash table and parallel helper threads.

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>
#include <pthread.h>
#if defined(__SSE2__)
#include <emmintrin.h>
#elif defined(__ARM_NEON)
#include <arm_neon.h>
#endif

typedef uint64_t U64;

enum { WHITE, BLACK };
enum { PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING };
static const int NO_PIECE = 12;

static inline int popcount(U64 b) { return __builtin_popcountll(b); }
static inline int lsb(U64 b) { return __builtin_ctzll(b); }
static inline int pop_lsb(U64& b) { int s = lsb(b); b &= b - 1; return s; }
static inline U64 bit(int s) { return 1ULL << s; }
static inline int file_of(int s) { return s & 7; }
static inline int rank_of(int s) { return s >> 3; }

static const U64 FILEA = 0x0101010101010101ULL, FILEH = FILEA << 7;
static const U64 RANK1 = 0xFFULL, RANK3 = RANK1 << 16, RANK6 = RANK1 << 40, RANK8 = RANK1 << 56;

// ---------------------------------------------------------------- moves
typedef uint16_t Move;
enum { F_QUIET = 0, F_DOUBLE = 1, F_KCASTLE = 2, F_QCASTLE = 3, F_CAPTURE = 4, F_EP = 5, F_PROMO = 8, F_PROMO_CAP = 12 };
static inline int mfrom(Move m) { return m & 63; }
static inline int mto(Move m) { return (m >> 6) & 63; }
static inline int mflag(Move m) { return m >> 12; }
static inline bool is_cap(Move m) { return mflag(m) & 4; }
static inline bool is_promo(Move m) { return mflag(m) & 8; }
static inline int promo_pt(Move m) { return KNIGHT + (mflag(m) & 3); }
static const Move MOVE_NONE = 0, MOVE_NULL = 65;

static std::string move_str(Move m) {
    if (m == MOVE_NONE) return "0000";
    std::string s;
    s += char('a' + file_of(mfrom(m))); s += char('1' + rank_of(mfrom(m)));
    s += char('a' + file_of(mto(m))); s += char('1' + rank_of(mto(m)));
    if (is_promo(m)) s += "nbrq"[mflag(m) & 3];
    return s;
}

// ---------------------------------------------------------------- attack tables
static U64 knightAtt[64], kingAtt[64], pawnAtt[2][64];
static U64 betweenBB[64][64], lineBB[64][64];
static U64 rookMask[64], bishopMask[64], rookMagic[64], bishopMagic[64];
static int rookShift[64], bishopShift[64];
static U64* rookTab[64];
static U64* bishopTab[64];
static U64 rookStore[102400], bishopStore[5248];

static U64 rnd_state = 0x9E3779B97F4A7C15ULL;
static U64 rnd64() {
    rnd_state ^= rnd_state >> 12; rnd_state ^= rnd_state << 25; rnd_state ^= rnd_state >> 27;
    return rnd_state * 2685821657736338717ULL;
}

static U64 slide_att(int sq, U64 occ, bool rook) {
    static const int dr[2][4] = {{1, 1, -1, -1}, {1, -1, 0, 0}};
    static const int df[2][4] = {{1, -1, 1, -1}, {0, 0, 1, -1}};
    U64 a = 0;
    for (int d = 0; d < 4; d++) {
        int r = rank_of(sq) + dr[rook][d], f = file_of(sq) + df[rook][d];
        while (r >= 0 && r < 8 && f >= 0 && f < 8) {
            a |= bit(r * 8 + f);
            if (occ & bit(r * 8 + f)) break;
            r += dr[rook][d]; f += df[rook][d];
        }
    }
    return a;
}

static void init_magics(bool rook) {
    static U64 occs[4096], atts[4096];
    static int stamp[4096];
    static int cur = 0;
    U64* store = rook ? rookStore : bishopStore;
    size_t off = 0;
    for (int sq = 0; sq < 64; sq++) {
        U64 edges = ((RANK1 | RANK8) & ~(RANK1 << (8 * rank_of(sq)))) | ((FILEA | FILEH) & ~(FILEA << file_of(sq)));
        U64 mask = slide_att(sq, 0, rook) & ~edges;
        int bits = popcount(mask), n = 1 << bits;
        U64 sub = 0; int i = 0;
        do { occs[i] = sub; atts[i] = slide_att(sq, sub, rook); i++; sub = (sub - mask) & mask; } while (sub);
        U64* tab = store + off; off += n;
        for (;;) {
            U64 magic = rnd64() & rnd64() & rnd64();
            if (popcount((mask * magic) >> 56) < 6) continue;
            ++cur; bool ok = true;
            for (i = 0; i < n; i++) {
                int idx = int((occs[i] * magic) >> (64 - bits));
                if (stamp[idx] != cur) { stamp[idx] = cur; tab[idx] = atts[i]; }
                else if (tab[idx] != atts[i]) { ok = false; break; }
            }
            if (ok) {
                if (rook) { rookMask[sq] = mask; rookMagic[sq] = magic; rookShift[sq] = 64 - bits; rookTab[sq] = tab; }
                else { bishopMask[sq] = mask; bishopMagic[sq] = magic; bishopShift[sq] = 64 - bits; bishopTab[sq] = tab; }
                break;
            }
        }
    }
}

static inline U64 rookAtt(int s, U64 occ) { return rookTab[s][((occ & rookMask[s]) * rookMagic[s]) >> rookShift[s]]; }
static inline U64 bishopAtt(int s, U64 occ) { return bishopTab[s][((occ & bishopMask[s]) * bishopMagic[s]) >> bishopShift[s]]; }

static void init_tables() {
    for (int s = 0; s < 64; s++) {
        int r = rank_of(s), f = file_of(s);
        static const int kn[8][2] = {{1, 2}, {2, 1}, {-1, 2}, {-2, 1}, {1, -2}, {2, -1}, {-1, -2}, {-2, -1}};
        for (auto& d : kn) { int rr = r + d[0], ff = f + d[1]; if (rr >= 0 && rr < 8 && ff >= 0 && ff < 8) knightAtt[s] |= bit(rr * 8 + ff); }
        for (int dr = -1; dr <= 1; dr++) for (int df = -1; df <= 1; df++) {
            if (!dr && !df) continue;
            int rr = r + dr, ff = f + df; if (rr >= 0 && rr < 8 && ff >= 0 && ff < 8) kingAtt[s] |= bit(rr * 8 + ff);
        }
        for (int df = -1; df <= 1; df += 2) {
            int ff = f + df; if (ff < 0 || ff > 7) continue;
            if (r < 7) pawnAtt[WHITE][s] |= bit((r + 1) * 8 + ff);
            if (r > 0) pawnAtt[BLACK][s] |= bit((r - 1) * 8 + ff);
        }
    }
    init_magics(true); init_magics(false);
    for (int a = 0; a < 64; a++) for (int b = 0; b < 64; b++) {
        if (a == b) continue;
        if (rookAtt(a, 0) & bit(b)) {
            lineBB[a][b] = (rookAtt(a, 0) & rookAtt(b, 0)) | bit(a) | bit(b);
            betweenBB[a][b] = rookAtt(a, bit(b)) & rookAtt(b, bit(a));
        } else if (bishopAtt(a, 0) & bit(b)) {
            lineBB[a][b] = (bishopAtt(a, 0) & bishopAtt(b, 0)) | bit(a) | bit(b);
            betweenBB[a][b] = bishopAtt(a, bit(b)) & bishopAtt(b, bit(a));
        }
    }
}

// ---------------------------------------------------------------- zobrist
static U64 zobPiece[12][64], zobCastle[16], zobEp[8], zobSide;
static int castleMask[64];
static void init_zobrist() {
    for (auto& a : zobPiece) for (auto& v : a) v = rnd64();
    for (auto& v : zobCastle) v = rnd64();
    for (auto& v : zobEp) v = rnd64();
    zobSide = rnd64();
    castleMask[4] = 3; castleMask[7] = 1; castleMask[0] = 2;
    castleMask[60] = 12; castleMask[63] = 4; castleMask[56] = 8;
}

// ================================================================ NETWORK
// Inputs: 768 binary piece-square indicators x[piece][square] (12 pieces x 64 squares).
// Hidden layer: NH units, unit n has pre-activation
//     z_n = bias_n + sum over pieces on board of W1[n][piece][square]
// and activation a_n = clip(z_n, 0, 8) / 8  (stored in eighths: integers 0..8).
// W1 is sparse.  Its column for input (piece, square) is the sum of two stored lists:
//   occCol[square]  - weights shared by all 12 piece inputs on that square (tied weights)
//   specCol[piece][square] - weights specific to that piece input.
// Two linear heads read the hidden layer plus a direct linear (skip) term from the inputs:
//     mg = psqMg . x + sum_n a_n * outMg[n]
//     eg = psqEg . x + sum_n a_n * outEg[n]
// A gate unit g = clip(phaseW . x, 0, 24) / 24 blends the heads:
//     value(white view) = g * mg + (1 - g) * eg
// The weights are exactly antisymmetric under colour reversal (every white unit has a
// mirrored black unit with negated output weights), so the value for the side to move is
// +value for White and -value for Black, plus the output bias TEMPO.
// The accumulator z is updated incrementally when a move changes inputs; that is an exact
// evaluation of the same sums.
//
// How the forward pass is carried out.  There is one copy of the first-layer weights: for
// every input column a list of blocks (eight consecutive units and their eight weights),
// w1Blk / w1W.  Hidden units are numbered in blocks of eight; which units share a block is
// only a storage choice.  When a move switches inputs off and on, the columns of exactly
// those inputs are subtracted from / added to the first-layer sums z, and the output sums
// are corrected by (new activation - old activation) * output weight for the touched units.
// Nothing in make / unmake / evaluate knows what any unit means: all of it is read from
// w1Blk, w1W, nBias, outMg, outEg.  The command "nettest" walks the move tree and compares
// with a plain from-scratch pass.
typedef int16_t v16 __attribute__((vector_size(16), may_alias));
typedef int32_t v32 __attribute__((vector_size(16), may_alias));
static const int NMAX = 16384;   // hidden unit slots
static const int ACT_ONE = 8;
static const int TEMPO = 12;
static const int OUT_MAX = 4000; // every output weight lies within +-OUT_MAX
#if defined(__SSE2__)
static inline v16 vclip(v16 x) { return (v16)_mm_min_epi16(_mm_max_epi16((__m128i)x, _mm_setzero_si128()), _mm_set1_epi16(ACT_ONE)); }
static inline v32 vmadd(v16 a, v16 b) { return (v32)_mm_madd_epi16((__m128i)a, (__m128i)b); }
#elif defined(__ARM_NEON)
static inline v16 vclip(v16 x) { return (v16)vminq_s16(vmaxq_s16((int16x8_t)x, vdupq_n_s16(0)), vdupq_n_s16(ACT_ONE)); }
static inline v32 vmadd(v16 a, v16 b) { return (v32)vpaddlq_s16(vmulq_s16((int16x8_t)a, (int16x8_t)b)); }
#else
static inline v16 vclip(v16 x) { for (int i = 0; i < 8; i++) x[i] = x[i] < 0 ? (int16_t)0 : (x[i] > ACT_ONE ? (int16_t)ACT_ONE : x[i]); return x; }
static inline v32 vmadd(v16 a, v16 b) { v32 r; for (int i = 0; i < 4; i++) r[i] = (int32_t)a[2 * i] * b[2 * i] + (int32_t)a[2 * i + 1] * b[2 * i + 1]; return r; }
#endif
static inline int hsum(v32 v) { return v[0] + v[1] + v[2] + v[3]; }
static int NB = 0, NH = 0;       // blocks of eight units, NH = 8 * NB unit slots
static long unitCount = 0;       // unit slots in use
alignas(64) static int16_t nBias[NMAX];
alignas(64) static int16_t outMg[NMAX];
alignas(64) static int16_t outEg[NMAX];
// Second hidden layer: two groups of L2N clipped-linear units, one group per king.  Every unit of
// a group reads the same weighted sum of first-layer activations (weights outK[group][unit n]):
//     d_c = sum_n a_n * outK[c][n]
//     h_cj = clip(d_c - l2Bias[j], 0, l2Cap[j])
// and the middlegame head adds  -+ sum_j h_cj * l2Out[j] / 8  (minus for White's king group).
alignas(64) static int16_t outK[2][NMAX];
static const int L2N = 4;
static const int l2Bias[L2N] = {64, 96, 128, 160};
static const int l2Cap[L2N] = {192, 160, 128, 96};
static const int l2Out[L2N] = {3, 15, 12, 15};
static inline int layer2(int d) {
    int v = 0;
    for (int j = 0; j < L2N; j++) { int h = d - l2Bias[j]; h = h < 0 ? 0 : (h > l2Cap[j] ? l2Cap[j] : h); v += h * l2Out[j]; }
    return v / 8;
}
struct Ent { uint16_t idx; int16_t w; };
static std::vector<Ent> tmpSpec[12][64], tmpOcc[64];   // weights as written by the builder
static std::vector<uint16_t> w1Blk;                    // first-layer weights: block index ...
static std::vector<v16> w1W;                           // ... and the eight weights of that block
static const uint16_t* w1B = nullptr;
static const v16* w1V = nullptr;
// column of input (piece, square) = spec list of (piece, square) + occ list of square (weights tied over the 12 pieces)
// Each column is stored sorted by block.  Blocks are numbered so that blocks whose units have no
// second-layer weight come first (below blkK), then blocks with both kinds of output weight, then
// (from blkKonly) blocks whose units feed only the second layer.  A column remembers where those
// two boundaries fall in its list, so zero output weights are never multiplied.
struct Col { uint32_t off, len, nA, nB; };
static Col specCol[12][64], occCol[64];
static int blkK = 0, blkKonly = 0;
static int psqMg[12][64], psqEg[12][64];
static const int phaseW[6] = {0, 1, 1, 2, 4, 0};

// direct linear term: piece values (middlegame head, endgame head)
static const int valMg[6] = {82, 405, 422, 600, 1230, 0};
static const int valEg[6] = {100, 368, 388, 645, 1180, 0};

// piece-square tables, written from White's view with rank 8 on the first row
static const int pstPawnMg[64] = {
      0,   0,   0,   0,   0,   0,   0,   0,
     30,  35,  40,  45,  45,  40,  35,  30,
     10,  15,  22,  30,  30,  22,  15,  10,
      2,   6,  12,  22,  22,  12,   6,   2,
     -4,   0,   8,  20,  20,   4,   0,  -4,
     -4,   0,   4,   6,   6,  -4,   2,  -4,
     -6,   2,   0, -14, -14,   8,   6,  -6,
      0,   0,   0,   0,   0,   0,   0,   0};
static const int pstPawnEg[64] = {
      0,   0,   0,   0,   0,   0,   0,   0,
     25,  25,  25,  25,  25,  25,  25,  25,
     15,  15,  15,  15,  15,  15,  15,  15,
      8,   8,   8,   8,   8,   8,   8,   8,
      3,   3,   2,   0,   0,   2,   3,   3,
      0,   0,  -2,  -2,  -2,  -2,   0,   0,
      2,   2,   2,   2,   2,   2,   2,   2,
      0,   0,   0,   0,   0,   0,   0,   0};
static const int pstKnightMg[64] = {
    -50, -25, -15, -10, -10, -15, -25, -50,
    -20,  -8,   5,  10,  10,   5,  -8, -20,
    -10,   8,  18,  22,  22,  18,   8, -10,
     -6,   8,  16,  22,  22,  16,   8,  -6,
     -8,   4,  12,  16,  16,  12,   4,  -8,
    -14,  -2,   6,   8,   8,   6,  -2, -14,
    -20, -12,  -4,   0,   0,  -4, -12, -20,
    -40, -18, -16, -14, -14, -16, -18, -40};
static const int pstBishopMg[64] = {
    -15,  -8,  -8,  -8,  -8,  -8,  -8, -15,
     -8,   0,   0,   0,   0,   0,   0,  -8,
     -5,   4,   6,   8,   8,   6,   4,  -5,
     -4,   6,   8,  12,  12,   8,   6,  -4,
     -4,   8,  10,  12,  12,  10,   8,  -4,
     -2,   8,   8,   6,   6,   8,   8,  -2,
     -4,  12,   4,   4,   4,   4,  12,  -4,
    -15,  -6, -12,  -8,  -8, -12,  -6, -15};
static const int pstRookMg[64] = {
      8,   8,  10,  12,  12,  10,   8,   8,
     18,  20,  22,  24,  24,  22,  20,  18,
      0,   4,   6,   8,   8,   6,   4,   0,
     -4,   0,   2,   4,   4,   2,   0,  -4,
     -8,  -2,   0,   2,   2,   0,  -2,  -8,
    -12,  -4,  -2,   0,   0,  -2,  -4, -12,
    -14,  -6,  -2,   0,   0,  -2,  -6, -14,
     -6,  -2,   4,   8,   8,   4,  -2,  -6};
static const int pstQueenMg[64] = {
     -6,  -2,   0,   2,   2,   0,  -2,  -6,
     -4,   0,   2,   4,   4,   2,   0,  -4,
     -2,   2,   4,   6,   6,   4,   2,  -2,
     -2,   2,   4,   6,   6,   4,   2,  -2,
     -2,   2,   4,   5,   5,   4,   2,  -2,
     -2,   2,   4,   4,   4,   4,   2,  -2,
     -4,   0,   3,   3,   3,   2,   0,  -4,
     -8,  -4,  -2,   2,  -2,  -4,  -4,  -8};
static const int pstKingMg[64] = {
    -70, -70, -70, -70, -70, -70, -70, -70,
    -65, -65, -65, -65, -65, -65, -65, -65,
    -60, -60, -60, -60, -60, -60, -60, -60,
    -55, -55, -60, -60, -60, -60, -55, -55,
    -45, -50, -55, -60, -60, -55, -50, -45,
    -35, -40, -45, -50, -50, -45, -40, -35,
     -5,  -5, -25, -40, -40, -25,  -5,  -5,
     20,  35,  12, -12,   0, -10,  38,  22};
static const int pstKingEg[64] = {
    -50, -30, -20, -15, -15, -20, -30, -50,
    -28, -10,   2,   8,   8,   2, -10, -28,
    -18,   4,  16,  24,  24,  16,   4, -18,
    -15,   8,  22,  32,  32,  22,   8, -15,
    -15,   5,  20,  30,  30,  20,   5, -15,
    -20,   0,  14,  20,  20,  14,   0, -20,
    -30, -12,   0,   5,   5,   0, -12, -30,
    -50, -30, -20, -15, -15, -20, -30, -50};
static const int rookRankEg[8] = {-4, -4, -2, 0, 2, 4, 10, 6};

static int cheb(int a, int b) { return std::max(std::abs(file_of(a) - file_of(b)), std::abs(rank_of(a) - rank_of(b))); }
static bool on_board(int r, int f) { return r >= 0 && r < 8 && f >= 0 && f < 8; }

struct Builder {
    int color;
    int cur = -1, used = 8;
    int sq(int s) const { return color == WHITE ? s : s ^ 56; }
    int new_block() {
        if (NB >= NMAX / 8) { fprintf(stderr, "too many units\n"); exit(1); }
        return NB++;
    }
    void fresh() { used = 8; }   // the next unit starts a new block
    void set(int n, int bias, int mg, int eg) {
        nBias[n] = (int16_t)bias; outMg[n] = int16_t(color == WHITE ? mg : -mg); outEg[n] = int16_t(color == WHITE ? eg : -eg);
        unitCount++;
    }
    int unit(int bias, int mg, int eg) {
        if (used == 8) { cur = new_block(); used = 0; }
        int n = cur * 8 + used++;
        set(n, bias, mg, eg);
        return n;
    }
    // second-layer weight of unit n: into the group of the owner's king (own) or the other king
    void kown(int n, int w) { outK[color][n] = (int16_t)w; }
    void kopp(int n, int w) { outK[color ^ 1][n] = (int16_t)w; }
    int unit_at(int blk, int slot, int bias, int mg, int eg) { int n = blk * 8 + slot; set(n, bias, mg, eg); return n; }
    void own(int n, int pt, int s, int w) { tmpSpec[color * 6 + pt][sq(s)].push_back({(uint16_t)n, (int16_t)w}); }
    void opp(int n, int pt, int s, int w) { tmpSpec[(color ^ 1) * 6 + pt][sq(s)].push_back({(uint16_t)n, (int16_t)w}); }
    void occ(int n, int s, int w) { tmpOcc[sq(s)].push_back({(uint16_t)n, (int16_t)w}); }
};

static void build_units(int color) {
    Builder b{color};
    const int ONE = ACT_ONE;
    // In this function squares are in the unit owner's frame (owner moves up the board).

    // --- line units: a slider on s "sees" t when every square between is empty.
    static const int dirs[8][2] = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}, {1, 1}, {1, -1}, {-1, 1}, {-1, -1}};
    static const int dirLine[8] = {0, 0, 1, 1, 2, 3, 3, 2};
    for (int s = 0; s < 64; s++) {
      int lb[4];   // the units of one source square and one line share a block
      for (int& x : lb) x = b.new_block();
      for (int d = 0; d < 8; d++) {
        std::vector<int> between;
        int r = rank_of(s) + dirs[d][0], f = file_of(s) + dirs[d][1];
        while (on_board(r, f)) {
            int t = r * 8 + f, n;
            if (d < 4) {  // orthogonal: rook full weight, queen half
                bool vertical = d < 2;
                n = b.unit_at(lb[dirLine[d]], vertical ? r : f, -6, vertical ? 24 : 12, vertical ? 28 : 24);
                b.own(n, ROOK, s, ONE); b.own(n, QUEEN, s, 7); b.opp(n, QUEEN, t, 6);
            } else {      // diagonal: bishop full weight, queen three eighths
                n = b.unit_at(lb[dirLine[d]], f, -6, r >= 4 ? 28 : 24, 28);
                b.own(n, BISHOP, s, ONE); b.own(n, QUEEN, s, 7); b.opp(n, ROOK, t, 6); b.opp(n, QUEEN, t, 6);
                if (on_board(r + 1, f - 1)) b.opp(n, PAWN, t + 7, -2);  // target guarded by a hostile pawn
                if (on_board(r + 1, f + 1)) b.opp(n, PAWN, t + 9, -2);
            }
            b.own(n, PAWN, t, -ONE);  // target holds an own pawn
            for (int u : between) b.occ(n, u, -ONE);
            between.push_back(t);
            r += dirs[d][0]; f += dirs[d][1];
        }
      }
    }
    // --- knight reach units
    static const int kn[8][2] = {{1, 2}, {2, 1}, {-1, 2}, {-2, 1}, {1, -2}, {2, -1}, {-1, -2}, {-2, -1}};
    for (int s = 0; s < 64; s++) { b.fresh(); for (auto& d : kn) {
        int r = rank_of(s) + d[0], f = file_of(s) + d[1];
        if (!on_board(r, f)) continue;
        int t = r * 8 + f;
        int n = b.unit(-6, 24, 24);
        b.own(n, KNIGHT, s, ONE); b.own(n, PAWN, t, -ONE); b.opp(n, ROOK, t, 6); b.opp(n, QUEEN, t, 6);
        if (on_board(r + 1, f - 1)) b.opp(n, PAWN, t + 7, -2);
        if (on_board(r + 1, f + 1)) b.opp(n, PAWN, t + 9, -2);
    } }
    // --- pawn structure units
    static const int passMg[8] = {0, 0, 5, 15, 35, 65, 100, 0};
    static const int passEg[8] = {0, 8, 12, 30, 55, 90, 130, 0};
    static const int freeMg[8] = {0, 0, 0, 5, 10, 20, 30, 0};
    static const int freeEg[8] = {0, 0, 4, 10, 22, 40, 60, 0};
    static const int protMg[8] = {0, 0, 5, 8, 12, 18, 25, 0};
    static const int protEg[8] = {0, 0, 6, 10, 18, 28, 40, 0};
    static const int oppKingEg[8] = {0, 0, -10, -20, -50, -90, -130, 0};
    static const int ownKingEg[8] = {0, 0, 5, 10, 25, 45, 60, 0};
    static const int phalMg[8] = {0, 4, 7, 12, 22, 40, 60, 0};
    static const int phalEg[8] = {0, 2, 5, 10, 18, 30, 45, 0};
    static const int suppMg[8] = {0, 0, 6, 9, 14, 22, 35, 0};
    static const int suppEg[8] = {0, 0, 4, 7, 12, 20, 30, 0};
    for (int s = 8; s < 56; s++) {
        int r = rank_of(s), f = file_of(s);
        b.fresh();
        auto span = [&](int n) {  // hostile pawns that stop or can capture this pawn; own pawns ahead
            for (int ff = f - 1; ff <= f + 1; ff++) {
                if (ff < 0 || ff > 7) continue;
                for (int rr = r + 1; rr < 7; rr++) b.opp(n, PAWN, rr * 8 + ff, -ONE);
            }
            for (int rr = r + 1; rr < 7; rr++) b.own(n, PAWN, rr * 8 + f, -ONE);
        };
        int n = b.unit(0, passMg[r], passEg[r]);            // passed pawn
        b.own(n, PAWN, s, ONE); span(n);
        n = b.unit(0, freeMg[r], freeEg[r]);                // passed pawn with an empty square ahead
        b.own(n, PAWN, s, ONE); span(n); b.occ(n, s + 8, -ONE);
        if (r >= 2) {
            n = b.unit(-ONE, protMg[r], protEg[r]);         // passed pawn guarded by an own pawn
            b.own(n, PAWN, s, ONE); span(n);
            if (f > 0) b.own(n, PAWN, s - 9, ONE);
            if (f < 7) b.own(n, PAWN, s - 7, ONE);
            n = b.unit(-ONE, 0, oppKingEg[r]);              // hostile king close to the square ahead
            b.own(n, PAWN, s, ONE); span(n);
            for (int k = 0; k < 64; k++) { int g = std::min(ONE, std::max(0, 10 - 2 * cheb(k, s + 8))); if (g) b.opp(n, KING, k, g); }
            n = b.unit(-ONE, 0, ownKingEg[r]);              // own king close to the square ahead
            b.own(n, PAWN, s, ONE); span(n);
            for (int k = 0; k < 64; k++) { int g = std::min(ONE, std::max(0, 10 - 2 * cheb(k, s + 8))); if (g) b.own(n, KING, k, g); }
        }
        n = b.unit(0, -10, -14);                            // isolated pawn
        b.own(n, PAWN, s, ONE);
        for (int ff = f - 1; ff <= f + 1; ff += 2) if (ff >= 0 && ff <= 7) for (int rr = 1; rr < 7; rr++) b.own(n, PAWN, rr * 8 + ff, -ONE);
        if (r >= 2) {
            n = b.unit(-ONE, -8, -20);                      // doubled pawn (an own pawn behind on the file)
            b.own(n, PAWN, s, ONE);
            for (int rr = 1; rr < r; rr++) b.own(n, PAWN, rr * 8 + f, ONE);
        }
        if (f < 7) {
            n = b.unit(-ONE, phalMg[r], phalEg[r]);         // pawns side by side
            b.own(n, PAWN, s, ONE); b.own(n, PAWN, s + 1, ONE);
        }
        if (r >= 2) {
            n = b.unit(-ONE, suppMg[r], suppEg[r]);         // pawn guarded by a pawn
            b.own(n, PAWN, s, ONE);
            if (f > 0) b.own(n, PAWN, s - 9, ONE);
            if (f < 7) b.own(n, PAWN, s - 7, ONE);
        }
        if (r <= 4) {
            n = b.unit(-ONE, -6, -8);                       // backward pawn: no own pawn level or behind beside it, advance square guarded
            b.own(n, PAWN, s, ONE);
            for (int ff = f - 1; ff <= f + 1; ff += 2) if (ff >= 0 && ff <= 7) for (int rr = 1; rr <= r; rr++) b.own(n, PAWN, rr * 8 + ff, -ONE);
            if (f > 0) b.opp(n, PAWN, s + 15, ONE);
            if (f < 7) b.opp(n, PAWN, s + 17, ONE);
        }
        // pawn attacks a hostile piece
        for (int df = -1; df <= 1; df += 2) {
            if (f + df < 0 || f + df > 7) continue;
            int t = s + 8 + df;
            n = b.unit(-ONE, 28, 20);
            b.own(n, PAWN, s, ONE);
            for (int pt = KNIGHT; pt <= QUEEN; pt++) b.opp(n, pt, t, ONE);
        }
    }
    // --- own pawns on squares of the colour of an own bishop
    for (int col = 0; col < 2; col++) {
        b.fresh();
        for (int p = 8; p < 56; p++) {
            if (((rank_of(p) + file_of(p)) & 1) != col) continue;
            bool centre = file_of(p) >= 2 && file_of(p) <= 5;
            int n = b.unit(-ONE, centre ? -4 : -3, centre ? -7 : -6);
            b.own(n, PAWN, p, ONE);
            for (int s = 0; s < 64; s++) if (((rank_of(s) + file_of(s)) & 1) == col) b.own(n, BISHOP, s, ONE);
        }
    }
    // --- bishop pair
    b.fresh();
    {
        int n = b.unit(-ONE, 25, 50);
        for (int s = 0; s < 64; s++) b.own(n, BISHOP, s, ONE);
    }
    // --- king shelter units
    for (int k = 0; k < 24; k++) {
        int r = rank_of(k), f = file_of(k);
        b.fresh();
        for (int df = -1; df <= 1; df++) {
            int ff = f + df; if (ff < 0 || ff > 7) continue;
            int n;
            if (r <= 1) {
                n = b.unit(-ONE, df ? 14 : 18, 0);   // own pawn directly in front
                b.own(n, KING, k, ONE); b.own(n, PAWN, (r + 1) * 8 + ff, ONE);
                n = b.unit(-ONE, df ? 7 : 9, 0);     // own pawn two ranks in front
                b.own(n, KING, k, ONE); b.own(n, PAWN, (r + 2) * 8 + ff, ONE);
                n = b.unit(-ONE, -15, 0);            // hostile pawn two ranks in front
                b.own(n, KING, k, ONE); b.opp(n, PAWN, (r + 2) * 8 + ff, ONE);
                n = b.unit(-ONE, -6, 0);             // hostile pawn three ranks in front
                b.own(n, KING, k, ONE); b.opp(n, PAWN, (r + 3) * 8 + ff, ONE);
            }
            n = b.unit(0, df ? -18 : -24, 0);        // no own pawn on this file
            b.kown(n, df ? 1 : 2);
            b.own(n, KING, k, ONE);
            for (int rr = 1; rr < 7; rr++) b.own(n, PAWN, rr * 8 + ff, -ONE);
            n = b.unit(0, df ? -10 : -14, 0);        // no hostile pawn on this file
            b.kown(n, 1);
            b.own(n, KING, k, ONE);
            for (int rr = 1; rr < 7; rr++) b.opp(n, PAWN, rr * 8 + ff, -ONE);
        }
    }
    // --- king attack units: a piece on s attacks square t next to (or two ranks in front of) the hostile king.
    // They feed only the second layer (group of the hostile king).
    {
        auto ring = [&](int n, int t) {   // hostile king positions for which t counts, and hostile pawns guarding t
            int tr = rank_of(t), tf = file_of(t);
            for (int k = 48; k < 64; k++) {
                int kr = rank_of(k), kf = file_of(k);
                if (k == t || std::abs(kf - tf) > 1) continue;
                if (std::abs(kr - tr) <= 1) b.opp(n, KING, k, ONE);
                else if (kr - tr == 2) b.opp(n, KING, k, 6);
            }
            if (on_board(tr + 1, tf - 1)) b.opp(n, PAWN, t + 7, -2);
            if (on_board(tr + 1, tf + 1)) b.opp(n, PAWN, t + 9, -2);
        };
        for (int s = 0; s < 64; s++) {
            b.fresh();
            for (int d = 0; d < 8; d++) {
                std::vector<int> between;
                int r = rank_of(s) + dirs[d][0], f = file_of(s) + dirs[d][1];
                while (on_board(r, f)) {
                    int t = r * 8 + f;
                    if (r >= 5) {
                        int n = b.unit(-ONE, 0, 0);
                        b.kopp(n, 3);
                        if (d < 4) b.own(n, ROOK, s, 5); else b.own(n, BISHOP, s, 3);
                        b.own(n, QUEEN, s, ONE);
                        ring(n, t);
                        for (int u : between) b.occ(n, u, -ONE);
                    }
                    between.push_back(t);
                    r += dirs[d][0]; f += dirs[d][1];
                }
            }
        }
        for (int s = 0; s < 64; s++) { b.fresh(); for (auto& d : kn) {
            int r = rank_of(s) + d[0], f = file_of(s) + d[1];
            if (!on_board(r, f) || r < 5) continue;
            int n = b.unit(-ONE, 0, 0);
            b.kopp(n, 3);
            b.own(n, KNIGHT, s, 4);
            ring(n, r * 8 + f);
        } }
        // a pawn attacks a square of the ring
        for (int s = 32; s < 48; s++) { b.fresh(); for (int df = -1; df <= 1; df += 2) {
            int r = rank_of(s) + 1, f = file_of(s) + df;
            if (!on_board(r, f)) continue;
            int n = b.unit(-ONE, 0, 0);
            b.kopp(n, 3);
            b.own(n, PAWN, s, 4);
            ring(n, r * 8 + f);
        } }
        b.fresh();
        int n = b.unit(0, 0, 0);             // the owner has a queen
        b.kopp(n, 8);
        for (int s = 0; s < 64; s++) b.own(n, QUEEN, s, ONE);
    }
    // --- rook file units
    b.fresh();
    for (int f = 0; f < 8; f++) for (int rk = 0; rk < 8; rk++) {
        int s = rk * 8 + f;
        int n = b.unit(0, 10, 5);                    // no own pawn on the file
        b.own(n, ROOK, s, ONE);
        for (int rr = 1; rr < 7; rr++) b.own(n, PAWN, rr * 8 + f, -ONE);
        n = b.unit(0, 15, 5);                        // no pawn at all on the file
        b.own(n, ROOK, s, ONE);
        for (int rr = 1; rr < 7; rr++) { b.own(n, PAWN, rr * 8 + f, -ONE); b.opp(n, PAWN, rr * 8 + f, -ONE); }
    }
    // --- outpost units (knight full, bishop half)
    b.fresh();
    for (int s = 24; s < 48; s++) {
        int r = rank_of(s), f = file_of(s);
        int n = b.unit(-ONE, 22, 12);
        b.own(n, KNIGHT, s, ONE); b.own(n, BISHOP, s, ONE / 2);
        if (f > 0) b.own(n, PAWN, s - 9, ONE);
        if (f < 7) b.own(n, PAWN, s - 7, ONE);
        for (int ff = f - 1; ff <= f + 1; ff += 2) if (ff >= 0 && ff <= 7) for (int rr = r + 1; rr < 7; rr++) b.opp(n, PAWN, rr * 8 + ff, -ONE);
    }
}

static long netParamCount = 0;
// store one input column: group the builder's (unit, weight) entries by block
static void pack_column(std::vector<Ent>& v, Col& c) {
    std::stable_sort(v.begin(), v.end(), [](const Ent& a, const Ent& b) { return a.idx < b.idx; });
    uint32_t off = (uint32_t)w1Blk.size();
    for (const Ent& e : v) {
        uint16_t blk = uint16_t(e.idx >> 3);
        if (w1Blk.size() == off || w1Blk.back() != blk) { w1Blk.push_back(blk); v16 zero = {0, 0, 0, 0, 0, 0, 0, 0}; w1W.push_back(zero); }
        w1W.back()[e.idx & 7] += e.w;
    }
    c.off = off; c.len = (uint32_t)w1Blk.size() - off; c.nA = c.nB = 0;
    for (uint32_t i = 0; i < c.len; i++) { if (w1Blk[off + i] < blkK) c.nA++; if (w1Blk[off + i] < blkKonly) c.nB++; }
}
// renumber the blocks: no second-layer weights first, then both, then second-layer only
static void order_blocks() {
    std::vector<int> cls(NB), perm(NB);
    for (int b = 0; b < NB; b++) {
        bool k = false, o = false;
        for (int j = 0; j < 8; j++) { int n = b * 8 + j; if (outK[0][n] || outK[1][n]) k = true; if (outMg[n] || outEg[n]) o = true; }
        cls[b] = !k ? 0 : (o ? 1 : 2);
    }
    int nb = 0;
    for (int c = 0; c < 3; c++) {
        if (c == 1) blkK = nb;
        if (c == 2) blkKonly = nb;
        for (int b = 0; b < NB; b++) if (cls[b] == c) perm[b] = nb++;
    }
    static int16_t tb[NMAX], tm[NMAX], te[NMAX], tk0[NMAX], tk1[NMAX];
    for (int n = 0; n < NB * 8; n++) { int m = perm[n >> 3] * 8 + (n & 7); tb[m] = nBias[n]; tm[m] = outMg[n]; te[m] = outEg[n]; tk0[m] = outK[0][n]; tk1[m] = outK[1][n]; }
    for (int n = 0; n < NB * 8; n++) { nBias[n] = tb[n]; outMg[n] = tm[n]; outEg[n] = te[n]; outK[0][n] = tk0[n]; outK[1][n] = tk1[n]; }
    auto fix = [&](std::vector<Ent>& v) { for (Ent& e : v) e.idx = uint16_t(perm[e.idx >> 3] * 8 + (e.idx & 7)); };
    for (int pc = 0; pc < 12; pc++) for (int s = 0; s < 64; s++) fix(tmpSpec[pc][s]);
    for (int s = 0; s < 64; s++) fix(tmpOcc[s]);
}
static void init_net() {
    NB = 0; unitCount = 0;
    build_units(WHITE);
    build_units(BLACK);
    NH = NB * 8;
    order_blocks();
    for (int n = 0; n < NH; n++) if (std::abs(outMg[n]) > OUT_MAX || std::abs(outEg[n]) > OUT_MAX) { fprintf(stderr, "output weight too large\n"); exit(1); }
    netParamCount = 0;
    for (int pc = 0; pc < 12; pc++) for (int s = 0; s < 64; s++) {
        netParamCount += (long)tmpSpec[pc][s].size();
        pack_column(tmpSpec[pc][s], specCol[pc][s]);
    }
    for (int s = 0; s < 64; s++) {
        netParamCount += 12L * (long)tmpOcc[s].size();
        pack_column(tmpOcc[s], occCol[s]);
    }
    w1B = w1Blk.data(); w1V = w1W.data();
    const int* mgT[6] = {pstPawnMg, pstKnightMg, pstBishopMg, pstRookMg, pstQueenMg, pstKingMg};
    for (int pt = 0; pt < 6; pt++) for (int s = 0; s < 64; s++) {
        int r = rank_of(s), f = file_of(s);
        int fd = std::min(f, 7 - f), rd = std::min(r, 7 - r);
        int mg = valMg[pt] + mgT[pt][s ^ 56], eg = valEg[pt];
        switch (pt) {
        case PAWN: eg += pstPawnEg[s ^ 56]; break;
        case KNIGHT: eg += 6 * (fd + rd) - 20; break;
        case BISHOP: eg += 3 * (fd + rd) - 9; break;
        case ROOK: eg += rookRankEg[r]; break;
        case QUEEN: eg += 5 * (fd + rd) - 14; break;
        default: eg += pstKingEg[s ^ 56]; break;
        }
        psqMg[pt][s] = mg; psqEg[pt][s] = eg;
        psqMg[6 + pt][s ^ 56] = -mg; psqEg[6 + pt][s ^ 56] = -eg;
    }
    netParamCount += 5L * unitCount + 2 * 768 + 12 + 1 + 3 * L2N;
}

// ---------------------------------------------------------------- position
static const int MAXPLY = 120;
static const int MAXHIST = 1400;
// A move's input switches (columns to subtract / add) are remembered and carried out when the
// network output is next needed; a move that is taken back before that costs nothing.
struct Undo { U64 key, checkers; int32_t smg, seg, sk[2]; int16_t castling, ep, half, captured; const struct Col* dc[8]; int8_t ds[8]; int nd; };
struct Position {
    U64 bt[6], bc[2];
    int8_t board[64];
    int stm, castling, ep, half, gamePly;
    int applied;   // moves below this index have their input switches carried out in z
    U64 key, checkers, pawnKey, npKey[2];
    int psqM, psqE, phase;
    // network state: first-layer sums of every hidden unit and the two output sums (in eighths)
    alignas(64) int16_t z[NMAX];
    int32_t smg, seg, sk[2];
    U64 keys[MAXHIST];
    Undo undo[MAXHIST];

    U64 occ() const { return bc[0] | bc[1]; }
    int king_sq(int c) const { return lsb(bt[KING] & bc[c]); }
    bool has_non_pawn(int c) const { return bc[c] & ~(bt[PAWN] | bt[KING]); }

    // input column switches on (sign +1) or off (-1): update first-layer sums and output sums
    inline void col_fwd(const Col& c, int sign, v32& am, v32& ae, v32& ak0, v32& ak1) {
        const uint16_t* bi = w1B + c.off; const v16* w = w1V + c.off;
        uint32_t i = 0;
        for (; i < c.nA; i++) {
            const int k = bi[i] * 8;
            v16* zp = (v16*)(z + k);
            const v16 o = *zp, n = sign > 0 ? o + w[i] : o - w[i];
            *zp = n;
            const v16 d = vclip(n) - vclip(o);
            am += vmadd(d, *(const v16*)(outMg + k)); ae += vmadd(d, *(const v16*)(outEg + k));
        }
        for (; i < c.nB; i++) {
            const int k = bi[i] * 8;
            v16* zp = (v16*)(z + k);
            const v16 o = *zp, n = sign > 0 ? o + w[i] : o - w[i];
            *zp = n;
            const v16 d = vclip(n) - vclip(o);
            am += vmadd(d, *(const v16*)(outMg + k)); ae += vmadd(d, *(const v16*)(outEg + k));
            ak0 += vmadd(d, *(const v16*)(outK[0] + k)); ak1 += vmadd(d, *(const v16*)(outK[1] + k));
        }
        for (; i < c.len; i++) {
            const int k = bi[i] * 8;
            v16* zp = (v16*)(z + k);
            const v16 o = *zp, n = sign > 0 ? o + w[i] : o - w[i];
            *zp = n;
            const v16 d = vclip(n) - vclip(o);
            ak0 += vmadd(d, *(const v16*)(outK[0] + k)); ak1 += vmadd(d, *(const v16*)(outK[1] + k));
        }
    }
    // same for the first-layer sums only (unmake restores the saved output sums)
    inline void col_z(const Col& c, int sign) {
        const uint16_t* bi = w1B + c.off; const v16* w = w1V + c.off; const uint32_t len = c.len;
        if (sign > 0) for (uint32_t i = 0; i < len; i++) { v16* zp = (v16*)(z + bi[i] * 8); *zp = *zp + w[i]; }
        else for (uint32_t i = 0; i < len; i++) { v16* zp = (v16*)(z + bi[i] * 8); *zp = *zp - w[i]; }
    }
    // output sums from the first-layer sums, all units
    void dense() {
        v32 am = {0, 0, 0, 0}, ae = {0, 0, 0, 0}, ak0 = {0, 0, 0, 0}, ak1 = {0, 0, 0, 0};
        for (int b = 0; b < NB; b++) {
            const v16 a = vclip(*(const v16*)(z + b * 8));
            am += vmadd(a, *(const v16*)(outMg + b * 8)); ae += vmadd(a, *(const v16*)(outEg + b * 8));
            ak0 += vmadd(a, *(const v16*)(outK[0] + b * 8)); ak1 += vmadd(a, *(const v16*)(outK[1] + b * 8));
        }
        smg = hsum(am); seg = hsum(ae); sk[0] = hsum(ak0); sk[1] = hsum(ak1);
    }
    inline void put(int pc, int s) {
        bt[pc % 6] |= bit(s); bc[pc / 6] |= bit(s); board[s] = (int8_t)pc; key ^= zobPiece[pc][s];
        if (pc % 6 == PAWN) pawnKey ^= zobPiece[pc][s]; else npKey[pc / 6] ^= zobPiece[pc][s];
        psqM += psqMg[pc][s]; psqE += psqEg[pc][s]; phase += phaseW[pc % 6];
    }
    inline void rem(int pc, int s) {
        bt[pc % 6] ^= bit(s); bc[pc / 6] ^= bit(s); board[s] = NO_PIECE; key ^= zobPiece[pc][s];
        if (pc % 6 == PAWN) pawnKey ^= zobPiece[pc][s]; else npKey[pc / 6] ^= zobPiece[pc][s];
        psqM -= psqMg[pc][s]; psqE -= psqEg[pc][s]; phase -= phaseW[pc % 6];
    }
    void clear() {
        memset(bt, 0, sizeof bt); memset(bc, 0, sizeof bc);
        for (auto& v : board) v = NO_PIECE;
        stm = WHITE; castling = 0; ep = -1; half = 0; gamePly = 0; key = 0; checkers = 0; pawnKey = 0; npKey[0] = npKey[1] = 0; applied = 0;
        psqM = psqE = phase = 0;
        for (int i = 0; i < NMAX; i++) z[i] = i < NH ? nBias[i] : (int16_t)0;
        dense();
    }
    U64 attackers_to(int s, U64 o) const {
        return (pawnAtt[BLACK][s] & bt[PAWN] & bc[WHITE]) | (pawnAtt[WHITE][s] & bt[PAWN] & bc[BLACK])
             | (knightAtt[s] & bt[KNIGHT]) | (kingAtt[s] & bt[KING])
             | (bishopAtt(s, o) & (bt[BISHOP] | bt[QUEEN])) | (rookAtt(s, o) & (bt[ROOK] | bt[QUEEN]));
    }
    bool attacked_by(int s, int c, U64 o) const {
        if (pawnAtt[c ^ 1][s] & bt[PAWN] & bc[c]) return true;
        if (knightAtt[s] & bt[KNIGHT] & bc[c]) return true;
        if (kingAtt[s] & bt[KING] & bc[c]) return true;
        if (bishopAtt(s, o) & (bt[BISHOP] | bt[QUEEN]) & bc[c]) return true;
        if (rookAtt(s, o) & (bt[ROOK] | bt[QUEEN]) & bc[c]) return true;
        return false;
    }
    void set_checkers() { checkers = attackers_to(king_sq(stm), occ()) & bc[stm ^ 1]; }

    void set_fen(const std::string& fen) {
        clear();
        std::istringstream ss(fen);
        std::string b, s, c, e; int hm = 0, fm = 1;
        ss >> b >> s >> c >> e; ss >> hm >> fm;
        int r = 7, f = 0;
        for (char ch : b) {
            if (ch == '/') { r--; f = 0; }
            else if (ch >= '1' && ch <= '8') f += ch - '0';
            else {
                const char* pcs = "PNBRQKpnbrqk"; const char* p = strchr(pcs, ch);
                if (p && r >= 0 && f < 8) {
                    int sq = r * 8 + f, pc = int(p - pcs);
                    put(pc, sq);
                    col_z(specCol[pc][sq], 1);
                    col_z(occCol[sq], 1);
                }
                f++;
            }
        }
        stm = (s == "b") ? BLACK : WHITE;
        for (char ch : c) {
            if (ch == 'K') castling |= 1; else if (ch == 'Q') castling |= 2; else if (ch == 'k') castling |= 4; else if (ch == 'q') castling |= 8;
        }
        // drop rights that the board does not support
        if (board[4] != KING) castling &= ~3;
        if (board[7] != ROOK) castling &= ~1;
        if (board[0] != ROOK) castling &= ~2;
        if (board[60] != 6 + KING) castling &= ~12;
        if (board[63] != 6 + ROOK) castling &= ~4;
        if (board[56] != 6 + ROOK) castling &= ~8;
        ep = -1;
        if (e.size() == 2 && e[0] >= 'a' && e[0] <= 'h') {
            int sq = (e[1] - '1') * 8 + (e[0] - 'a');
            if (pawnAtt[stm ^ 1][sq] & bt[PAWN] & bc[stm]) ep = sq;
        }
        half = hm;
        key ^= zobCastle[castling];
        if (ep >= 0) key ^= zobEp[ep & 7];
        if (stm == BLACK) key ^= zobSide;
        gamePly = 0; keys[0] = key;
        set_checkers();
        dense();
    }

    void make(Move m) {
        Undo& u = undo[gamePly];
        u.key = key; u.checkers = checkers; u.castling = (int16_t)castling; u.ep = (int16_t)ep; u.half = (int16_t)half;
        int from = mfrom(m), to = mto(m), fl = mflag(m), pc = board[from], us = stm, them = us ^ 1;
        u.nd = 0;
        auto gpc = [&](int p, int s, int sign) { u.dc[u.nd] = &specCol[p][s]; u.ds[u.nd++] = (int8_t)sign; };   // input (piece p, square s) switches on / off
        auto gocc = [&](int s, int sign) { u.dc[u.nd] = &occCol[s]; u.ds[u.nd++] = (int8_t)sign; };             // square s becomes occupied / empty
        half++;
        if (ep >= 0) key ^= zobEp[ep & 7];
        ep = -1;
        int cap = NO_PIECE;
        if (fl & 4) {
            int csq = (fl == F_EP) ? (us == WHITE ? to - 8 : to + 8) : to;
            cap = board[csq]; rem(cap, csq); gpc(cap, csq, -1);
            if (fl == F_EP) gocc(csq, -1);
            half = 0;
        }
        u.captured = (int16_t)cap;
        rem(pc, from); gpc(pc, from, -1); gocc(from, -1);
        int npc = (fl & 8) ? us * 6 + promo_pt(m) : pc;
        put(npc, to); gpc(npc, to, 1);
        if (!(fl & 4) || fl == F_EP) gocc(to, 1);
        if (pc % 6 == PAWN) {
            half = 0;
            if (fl == F_DOUBLE) {
                int e = (from + to) / 2;
                if (pawnAtt[us][e] & bt[PAWN] & bc[them]) { ep = e; key ^= zobEp[e & 7]; }
            }
        } else if (fl == F_KCASTLE) {
            int rk = us * 6 + ROOK;
            rem(rk, to + 1); gpc(rk, to + 1, -1); gocc(to + 1, -1); put(rk, to - 1); gpc(rk, to - 1, 1); gocc(to - 1, 1);
        } else if (fl == F_QCASTLE) {
            int rk = us * 6 + ROOK;
            rem(rk, to - 2); gpc(rk, to - 2, -1); gocc(to - 2, -1); put(rk, to + 1); gpc(rk, to + 1, 1); gocc(to + 1, 1);
        }
        int nc = castling & ~(castleMask[from] | castleMask[to]);
        if (nc != castling) { key ^= zobCastle[castling] ^ zobCastle[nc]; castling = nc; }
        stm = them; key ^= zobSide;
        gamePly++; keys[gamePly] = key;
        checkers = attackers_to(king_sq(them), occ()) & bc[us];
    }
    void unmake(Move m) {
        gamePly--;
        const Undo& u = undo[gamePly];
        stm ^= 1;
        int us = stm, from = mfrom(m), to = mto(m), fl = mflag(m);
        if (applied > gamePly) {
            for (int i = u.nd - 1; i >= 0; i--) col_z(*u.dc[i], -u.ds[i]);
            smg = u.smg; seg = u.seg; sk[0] = u.sk[0]; sk[1] = u.sk[1];
            applied = gamePly;
        }
        if (fl == F_KCASTLE) {
            int rk = us * 6 + ROOK; rem(rk, to - 1); put(rk, to + 1);
        } else if (fl == F_QCASTLE) {
            int rk = us * 6 + ROOK; rem(rk, to + 1); put(rk, to - 2);
        }
        int npc = board[to];
        rem(npc, to);
        int pc = (fl & 8) ? us * 6 + PAWN : npc;
        put(pc, from);
        if (fl & 4) {
            int csq = (fl == F_EP) ? (us == WHITE ? to - 8 : to + 8) : to;
            put(u.captured, csq);
        }
        key = u.key; checkers = u.checkers; castling = u.castling; ep = u.ep; half = u.half;
    }
    void make_null() {
        Undo& u = undo[gamePly];
        u.key = key; u.checkers = checkers; u.castling = (int16_t)castling; u.ep = (int16_t)ep; u.half = (int16_t)half;
        u.nd = 0;
        if (ep >= 0) key ^= zobEp[ep & 7];
        ep = -1; half++;
        stm ^= 1; key ^= zobSide;
        gamePly++; keys[gamePly] = key;
        checkers = 0;
    }
    void unmake_null() {
        gamePly--;
        const Undo& u = undo[gamePly];
        stm ^= 1; key = u.key; checkers = u.checkers; ep = u.ep; half = u.half;
        if (applied > gamePly) applied = gamePly;
    }
    // carry out the remembered input switches of all moves made since the last network output
    void flush() {
        while (applied < gamePly) {
            Undo& u = undo[applied++];
            u.smg = smg; u.seg = seg; u.sk[0] = sk[0]; u.sk[1] = sk[1];
            if (!u.nd) continue;
            v32 am = {0, 0, 0, 0}, ae = {0, 0, 0, 0}, ak0 = {0, 0, 0, 0}, ak1 = {0, 0, 0, 0};
            for (int i = 0; i < u.nd; i++) col_fwd(*u.dc[i], u.ds[i], am, ae, ak0, ak1);
            smg += hsum(am); seg += hsum(ae); sk[0] += hsum(ak0); sk[1] += hsum(ak1);
        }
    }

    U64 pinned() const {
        int us = stm, ksq = king_sq(us);
        U64 pin = 0, o = occ();
        U64 snipers = ((rookAtt(ksq, 0) & (bt[ROOK] | bt[QUEEN])) | (bishopAtt(ksq, 0) & (bt[BISHOP] | bt[QUEEN]))) & bc[us ^ 1];
        while (snipers) {
            int s = pop_lsb(snipers);
            U64 b = betweenBB[ksq][s] & o;
            if (b && !(b & (b - 1))) pin |= b & bc[us];
        }
        return pin;
    }
    bool legal(Move m, U64 pin) const {
        int us = stm, them = us ^ 1, from = mfrom(m), to = mto(m), fl = mflag(m), ksq = king_sq(us);
        if (fl == F_EP) {
            int csq = to + (us == WHITE ? -8 : 8);
            U64 o2 = (occ() ^ bit(from) ^ bit(csq)) | bit(to);
            if (rookAtt(ksq, o2) & (bt[ROOK] | bt[QUEEN]) & bc[them]) return false;
            if (bishopAtt(ksq, o2) & (bt[BISHOP] | bt[QUEEN]) & bc[them]) return false;
            if (knightAtt[ksq] & bt[KNIGHT] & bc[them]) return false;
            if (pawnAtt[us][ksq] & bt[PAWN] & bc[them] & ~bit(csq)) return false;
            return true;
        }
        if (from == ksq) return !attacked_by(to, them, occ() ^ bit(from));
        if (checkers) {
            if (checkers & (checkers - 1)) return false;
            int csq = lsb(checkers);
            if (!((betweenBB[ksq][csq] | checkers) & bit(to))) return false;
        }
        return !(pin & bit(from)) || (lineBB[from][ksq] & bit(to));
    }
    // squares from which each piece type would check the hostile king, and own pieces shielding a discovered check
    struct CheckInfo { U64 sq[6]; U64 disc; int ksq; };
    void check_info(CheckInfo& ci) const {
        int us = stm, them = us ^ 1, k = king_sq(them); U64 o = occ();
        ci.ksq = k;
        ci.sq[PAWN] = pawnAtt[them][k]; ci.sq[KNIGHT] = knightAtt[k];
        ci.sq[BISHOP] = bishopAtt(k, o); ci.sq[ROOK] = rookAtt(k, o);
        ci.sq[QUEEN] = ci.sq[BISHOP] | ci.sq[ROOK]; ci.sq[KING] = 0;
        ci.disc = 0;
        U64 snipers = ((rookAtt(k, 0) & (bt[ROOK] | bt[QUEEN])) | (bishopAtt(k, 0) & (bt[BISHOP] | bt[QUEEN]))) & bc[us];
        while (snipers) {
            int s = pop_lsb(snipers);
            U64 b = betweenBB[k][s] & o;
            if (b && !(b & (b - 1))) ci.disc |= b & bc[us];
        }
    }
    bool gives_check(Move m, const CheckInfo& ci) const {
        int from = mfrom(m), to = mto(m);
        int pt = is_promo(m) ? promo_pt(m) : board[from] % 6;
        if (ci.sq[pt] & bit(to)) return true;
        if ((ci.disc & bit(from)) && !(lineBB[from][ci.ksq] & bit(to))) return true;
        return false;
    }
    bool is_draw() const {
        if (half >= 100) return true;
        int lim = std::max(0, gamePly - half);
        for (int i = gamePly - 2; i >= lim; i -= 2) if (keys[i] == key) return true;
        if (!(bt[PAWN] | bt[ROOK] | bt[QUEEN]) && popcount(bt[KNIGHT] | bt[BISHOP]) <= 1) return true;
        return false;
    }
    bool see_ge(Move m, int thr) const;

    // Network output from the incrementally maintained sums.
    int evaluate() {
        if (applied < gamePly) flush();
        int mg = psqM + smg / ACT_ONE - layer2(sk[0]) + layer2(sk[1]), eg = psqE + seg / ACT_ONE;
        int g = phase < 0 ? 0 : (phase > 24 ? 24 : phase);
        int v = (mg * g + eg * (24 - g)) / 24;
        return (stm == WHITE ? v : -v) + TEMPO;
    }
    // Same network evaluated from scratch (used to verify the incremental sums).
    int evaluate_scratch() const {
        std::vector<int> z(NH, 0);
        for (int i = 0; i < NH; i++) z[i] = nBias[i];
        int pm = 0, pe = 0, ph = 0;
        for (int s = 0; s < 64; s++) {
            int pc = board[s]; if (pc == NO_PIECE) continue;
            pm += psqMg[pc][s]; pe += psqEg[pc][s]; ph += phaseW[pc % 6];
            for (int part = 0; part < 2; part++) {
                uint32_t off = part ? occCol[s].off : specCol[pc][s].off, len = part ? occCol[s].len : specCol[pc][s].len;
                for (uint32_t i = 0; i < len; i++) for (int j = 0; j < 8; j++) z[w1Blk[off + i] * 8 + j] += w1W[off + i][j];
            }
        }
        long smg = 0, seg = 0, k0 = 0, k1 = 0;
        for (int i = 0; i < NH; i++) { int a = std::min(ACT_ONE, std::max(0, z[i])); smg += a * outMg[i]; seg += a * outEg[i]; k0 += a * outK[0][i]; k1 += a * outK[1][i]; }
        int mg = pm + int(smg / ACT_ONE) - layer2((int)k0) + layer2((int)k1), eg = pe + int(seg / ACT_ONE);
        int g = std::min(24, std::max(0, ph));
        int v = (mg * g + eg * (24 - g)) / 24;
        return (stm == WHITE ? v : -v) + TEMPO;
    }
};

// exchange values used only by the search for ordering and pruning captures
static const int seeVal[7] = {100, 320, 330, 500, 950, 20000, 0};

bool Position::see_ge(Move m, int thr) const {
    int fl = mflag(m);
    if (fl == F_KCASTLE || fl == F_QCASTLE) return thr <= 0;
    int from = mfrom(m), to = mto(m);
    int swap = ((fl == F_EP) ? seeVal[PAWN] : (board[to] == NO_PIECE ? 0 : seeVal[board[to] % 6])) - thr;
    int mover = board[from] % 6;
    if (fl & 8) { swap += seeVal[promo_pt(m)] - seeVal[PAWN]; mover = promo_pt(m); }
    if (swap < 0) return false;
    swap = seeVal[mover] - swap;
    if (swap <= 0) return true;
    U64 o = (occ() ^ bit(from)) | bit(to);
    if (fl == F_EP) o ^= bit(to + (stm == WHITE ? -8 : 8));
    U64 att = attackers_to(to, o);
    U64 diag = bt[BISHOP] | bt[QUEEN], orth = bt[ROOK] | bt[QUEEN];
    int side = stm, res = 1;
    for (;;) {
        side ^= 1; att &= o;
        U64 sa = att & bc[side], b;
        if (!sa) break;
        res ^= 1;
        if ((b = sa & bt[PAWN])) { if ((swap = seeVal[PAWN] - swap) < res) break; o ^= b & -b; att |= bishopAtt(to, o) & diag; }
        else if ((b = sa & bt[KNIGHT])) { if ((swap = seeVal[KNIGHT] - swap) < res) break; o ^= b & -b; }
        else if ((b = sa & bt[BISHOP])) { if ((swap = seeVal[BISHOP] - swap) < res) break; o ^= b & -b; att |= bishopAtt(to, o) & diag; }
        else if ((b = sa & bt[ROOK])) { if ((swap = seeVal[ROOK] - swap) < res) break; o ^= b & -b; att |= rookAtt(to, o) & orth; }
        else if ((b = sa & bt[QUEEN])) { if ((swap = seeVal[QUEEN] - swap) < res) break; o ^= b & -b; att |= (bishopAtt(to, o) & diag) | (rookAtt(to, o) & orth); }
        else return (att & ~bc[side]) ? res ^ 1 : res;
    }
    return res;
}

// ---------------------------------------------------------------- move generation
struct MoveList { Move m[256]; int s[256]; int n; };
static inline void add_move(MoveList& ml, int from, int to, int fl) { ml.m[ml.n++] = Move(from | (to << 6) | (fl << 12)); }

static void gen_moves(const Position& p, MoveList& ml, bool noisy) {
    ml.n = 0;
    int us = p.stm, them = us ^ 1;
    U64 own = p.bc[us], opp = p.bc[them], occ = own | opp, empty = ~occ;
    U64 pawns = p.bt[PAWN] & own;
    int up = us == WHITE ? 8 : -8;
    U64 promoRank = us == WHITE ? RANK8 : RANK1, r3 = us == WHITE ? RANK3 : RANK6;
    U64 push = (us == WHITE ? pawns << 8 : pawns >> 8) & empty;
    U64 dbl = (us == WHITE ? (push & r3) << 8 : (push & r3) >> 8) & empty;
    U64 capL = (us == WHITE ? (pawns & ~FILEA) << 7 : (pawns & ~FILEA) >> 9) & opp;
    U64 capR = (us == WHITE ? (pawns & ~FILEH) << 9 : (pawns & ~FILEH) >> 7) & opp;
    U64 b;
    b = push & promoRank;
    while (b) { int to = pop_lsb(b), from = to - up; add_move(ml, from, to, F_PROMO + 3); if (!noisy) { add_move(ml, from, to, F_PROMO + 2); add_move(ml, from, to, F_PROMO + 1); add_move(ml, from, to, F_PROMO); } }
    b = capL & promoRank;
    while (b) { int to = pop_lsb(b), from = to - (up - 1); add_move(ml, from, to, F_PROMO_CAP + 3); if (!noisy) { add_move(ml, from, to, F_PROMO_CAP + 2); add_move(ml, from, to, F_PROMO_CAP + 1); add_move(ml, from, to, F_PROMO_CAP); } }
    b = capR & promoRank;
    while (b) { int to = pop_lsb(b), from = to - (up + 1); add_move(ml, from, to, F_PROMO_CAP + 3); if (!noisy) { add_move(ml, from, to, F_PROMO_CAP + 2); add_move(ml, from, to, F_PROMO_CAP + 1); add_move(ml, from, to, F_PROMO_CAP); } }
    b = capL & ~promoRank;
    while (b) { int to = pop_lsb(b); add_move(ml, to - (up - 1), to, F_CAPTURE); }
    b = capR & ~promoRank;
    while (b) { int to = pop_lsb(b); add_move(ml, to - (up + 1), to, F_CAPTURE); }
    if (p.ep >= 0) {
        b = pawnAtt[them][p.ep] & pawns;
        while (b) { int from = pop_lsb(b); add_move(ml, from, p.ep, F_EP); }
    }
    if (!noisy) {
        b = push & ~promoRank;
        while (b) { int to = pop_lsb(b); add_move(ml, to - up, to, F_QUIET); }
        b = dbl;
        while (b) { int to = pop_lsb(b); add_move(ml, to - 2 * up, to, F_DOUBLE); }
    }
    U64 targets = noisy ? opp : ~own;
    U64 pcs = p.bt[KNIGHT] & own;
    while (pcs) { int s = pop_lsb(pcs); U64 a = knightAtt[s] & targets; while (a) { int to = pop_lsb(a); add_move(ml, s, to, (opp & bit(to)) ? F_CAPTURE : F_QUIET); } }
    pcs = p.bt[BISHOP] & own;
    while (pcs) { int s = pop_lsb(pcs); U64 a = bishopAtt(s, occ) & targets; while (a) { int to = pop_lsb(a); add_move(ml, s, to, (opp & bit(to)) ? F_CAPTURE : F_QUIET); } }
    pcs = p.bt[ROOK] & own;
    while (pcs) { int s = pop_lsb(pcs); U64 a = rookAtt(s, occ) & targets; while (a) { int to = pop_lsb(a); add_move(ml, s, to, (opp & bit(to)) ? F_CAPTURE : F_QUIET); } }
    pcs = p.bt[QUEEN] & own;
    while (pcs) { int s = pop_lsb(pcs); U64 a = (rookAtt(s, occ) | bishopAtt(s, occ)) & targets; while (a) { int to = pop_lsb(a); add_move(ml, s, to, (opp & bit(to)) ? F_CAPTURE : F_QUIET); } }
    {
        int s = p.king_sq(us); U64 a = kingAtt[s] & targets;
        while (a) { int to = pop_lsb(a); add_move(ml, s, to, (opp & bit(to)) ? F_CAPTURE : F_QUIET); }
    }
    if (!noisy && !p.checkers) {
        if (us == WHITE) {
            if ((p.castling & 1) && !(occ & 0x60ULL) && !p.attacked_by(5, them, occ)) add_move(ml, 4, 6, F_KCASTLE);
            if ((p.castling & 2) && !(occ & 0x0EULL) && !p.attacked_by(3, them, occ)) add_move(ml, 4, 2, F_QCASTLE);
        } else {
            if ((p.castling & 4) && !(occ & (0x60ULL << 56)) && !p.attacked_by(61, them, occ)) add_move(ml, 60, 62, F_KCASTLE);
            if ((p.castling & 8) && !(occ & (0x0EULL << 56)) && !p.attacked_by(59, them, occ)) add_move(ml, 60, 58, F_QCASTLE);
        }
    }
}

static U64 perft(Position& p, int depth) {
    MoveList ml; gen_moves(p, ml, false);
    U64 pin = p.pinned(), n = 0;
    for (int i = 0; i < ml.n; i++) {
        if (!p.legal(ml.m[i], pin)) continue;
        if (depth == 1) { n++; continue; }
        p.make(ml.m[i]);
        n += perft(p, depth - 1);
        p.unmake(ml.m[i]);
    }
    return n;
}
// walks the tree and checks the incremental network sums against a from-scratch pass
static U64 nettest(Position& p, int depth, U64& bad) {
    if (p.evaluate() != p.evaluate_scratch()) bad++;
    if (depth == 0) return 1;
    MoveList ml; gen_moves(p, ml, false);
    U64 pin = p.pinned(), n = 0;
    for (int i = 0; i < ml.n; i++) {
        if (!p.legal(ml.m[i], pin)) continue;
        U64 k = p.key;
        p.make(ml.m[i]);
        n += nettest(p, depth - 1, bad);
        p.unmake(ml.m[i]);
        if (p.key != k) bad++;
    }
    return n;
}

// ---------------------------------------------------------------- hash table
static const int VALUE_MATE = 32000, VALUE_MATE_BOUND = 31000, VALUE_INF = 32500, VALUE_NONE = 32600;
enum { B_NONE = 0, B_UPPER = 1, B_LOWER = 2, B_EXACT = 3 };
struct TTEntry { uint16_t key16; uint16_t move; int16_t score; int16_t eval; uint8_t depth; uint8_t genBound; };
struct TTCluster { TTEntry e[3]; uint16_t pad; };
struct TT {
    TTCluster* table = nullptr; size_t clusters = 0; uint8_t gen = 0;
    void resize(size_t mb) {
        free(table);
        clusters = mb * 1024 * 1024 / sizeof(TTCluster);
        table = (TTCluster*)malloc(clusters * sizeof(TTCluster));
        clear();
    }
    void clear() { memset((void*)table, 0, clusters * sizeof(TTCluster)); gen = 0; }
    void new_search() { gen = uint8_t((gen + 4) & 0xFC); }
    TTCluster* cluster(U64 key) const { return &table[(size_t)(((unsigned __int128)key * clusters) >> 64)]; }
    bool probe(U64 key, TTEntry& out) const {
        TTCluster* c = cluster(key); uint16_t k = (uint16_t)key;
        for (int i = 0; i < 3; i++) if (c->e[i].key16 == k && (c->e[i].genBound & 3)) { out = c->e[i]; return true; }
        return false;
    }
    void store(U64 key, Move m, int score, int eval, int depth, int bound) {
        TTCluster* c = cluster(key); uint16_t k = (uint16_t)key;
        TTEntry* r = &c->e[0];
        for (int i = 0; i < 3; i++) {
            TTEntry* e = &c->e[i];
            if (!(e->genBound & 3) || e->key16 == k) { r = e; break; }
            int ageE = (gen - (e->genBound & 0xFC)) & 0xFC, ageR = (gen - (r->genBound & 0xFC)) & 0xFC;
            if (e->depth - 2 * ageE < r->depth - 2 * ageR) r = e;
        }
        bool same = r->key16 == k && (r->genBound & 3);
        if (same && m == MOVE_NONE) m = r->move;
        if (!same || bound == B_EXACT || depth + 4 > r->depth || (r->genBound & 0xFC) != gen) {
            r->key16 = k; r->move = m; r->score = (int16_t)score; r->eval = (int16_t)eval;
            r->depth = (uint8_t)depth; r->genBound = uint8_t(gen | bound);
        } else if (m && !r->move) r->move = m;
    }
};
static TT tt;
static inline int score_to_tt(int s, int ply) { return s >= VALUE_MATE_BOUND ? s + ply : (s <= -VALUE_MATE_BOUND ? s - ply : s); }
static inline int score_from_tt(int s, int ply) { return s >= VALUE_MATE_BOUND ? s - ply : (s <= -VALUE_MATE_BOUND ? s + ply : s); }

// ---------------------------------------------------------------- search
struct Stack {
    int ply; Move move, excluded, killers[2]; int staticEval; int pc; int dext;
    int16_t (*cont)[64];
};

struct Limits {
    bool useTime = false; int64_t softMs = 0, hardMs = 0; int depth = MAXPLY - 2; U64 nodes = 0;
};
static Limits limits;
static std::atomic<bool> stopFlag(false);
static std::chrono::steady_clock::time_point startTime;
static int64_t elapsed_ms() { return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - startTime).count(); }

static int lmrTable[64][64];
static void init_search_tables() {
    for (int d = 1; d < 64; d++) for (int m = 1; m < 64; m++) lmrTable[d][m] = int(0.8 + std::log(d) * std::log(m) / 2.4);
}

static const int TT_SCORE = 1 << 30, GOODCAP = 1 << 24, KILLER_SCORE = 1 << 22;
static const int HIST_MAX = 16384;
static inline void hist_update(int16_t& h, int bonus) { h = int16_t(h + bonus - h * std::abs(bonus) / HIST_MAX); }

static const int CORR_SIZE = 16384, CORR_GRAIN = 256, CORR_LIMIT = 40 * CORR_GRAIN;
struct Worker;
static std::vector<Worker*> workers;

struct Worker {
    Position pos;
    int id = 0;
    U64 nodes = 0;
    int rootDepth = 0, selDepth = 0, completedDepth = 0, nmpMinPly = 0;
    Move rootBest = MOVE_NONE; int rootScore = 0;
    int16_t butterfly[2][4096];
    int16_t captHist[12][64][6];
    int16_t contHist[13][64][12][64];
    Move counter[13][64];
    int16_t corrPawn[2][CORR_SIZE], corrNp[2][2][CORR_SIZE];
    Stack stack[MAXPLY + 12];
    Move pv[MAXPLY + 2][MAXPLY + 2];
    int pvLen[MAXPLY + 2];

    void clear_history() {
        memset(butterfly, 0, sizeof butterfly); memset(captHist, 0, sizeof captHist);
        memset(contHist, 0, sizeof contHist); memset(counter, 0, sizeof counter);
        memset(corrPawn, 0, sizeof corrPawn); memset(corrNp, 0, sizeof corrNp);
    }
    void check_time() {
        if (id != 0) return;
        if (limits.useTime && elapsed_ms() >= limits.hardMs) stopFlag = true;
        if (limits.nodes) { U64 t = 0; for (Worker* w : workers) t += w->nodes; if (t >= limits.nodes) stopFlag = true; }
    }
    // search-side correction of the network output from earlier search results in similar positions
    int corrected(int raw) const {
        const int us = pos.stm;
        int c = 2 * corrPawn[us][pos.pawnKey & (CORR_SIZE - 1)] + corrNp[us][0][pos.npKey[0] & (CORR_SIZE - 1)] + corrNp[us][1][pos.npKey[1] & (CORR_SIZE - 1)];
        int v = raw + c / (2 * CORR_GRAIN);
        return std::max(-VALUE_MATE_BOUND + 1, std::min(VALUE_MATE_BOUND - 1, v));
    }
    void corr_update(int diff, int depth) {
        const int us = pos.stm;
        const int w = std::min(depth + 1, 16);
        const int target = std::max(-CORR_LIMIT, std::min(CORR_LIMIT, diff * CORR_GRAIN));
        auto upd = [&](int16_t& e) { e = int16_t((e * (256 - w) + target * w) / 256); };
        upd(corrPawn[us][pos.pawnKey & (CORR_SIZE - 1)]);
        upd(corrNp[us][0][pos.npKey[0] & (CORR_SIZE - 1)]);
        upd(corrNp[us][1][pos.npKey[1] & (CORR_SIZE - 1)]);
    }
    int quiet_hist(const Stack* ss, int us, Move m, int pc) const {
        int to = mto(m);
        return butterfly[us][m & 4095] + (ss - 1)->cont[pc][to] + (ss - 2)->cont[pc][to];
    }
    void score_moves(MoveList& ml, Move ttMove, const Stack* ss) {
        int us = pos.stm;
        Move cm = (ss - 1)->move != MOVE_NONE && (ss - 1)->move != MOVE_NULL ? counter[(ss - 1)->pc][mto((ss - 1)->move)] : MOVE_NONE;
        for (int i = 0; i < ml.n; i++) {
            Move m = ml.m[i];
            int pc = pos.board[mfrom(m)], fl = mflag(m);
            if (m == ttMove) ml.s[i] = TT_SCORE;
            else if (fl & 4) {
                int victim = fl == F_EP ? PAWN : pos.board[mto(m)] % 6;
                ml.s[i] = GOODCAP + (victim + 1) * 4096 + captHist[pc][mto(m)][victim] / 8;
                if (fl & 8) ml.s[i] += (fl & 3) == 3 ? 8 * 4096 : -3 * GOODCAP;
            } else if (fl & 8) ml.s[i] = (fl & 3) == 3 ? GOODCAP + 7 * 4096 : -2 * GOODCAP;
            else if (m == ss->killers[0]) ml.s[i] = KILLER_SCORE + 2;
            else if (m == ss->killers[1]) ml.s[i] = KILLER_SCORE + 1;
            else if (m == cm) ml.s[i] = KILLER_SCORE;
            else ml.s[i] = quiet_hist(ss, us, m, pc);
        }
    }
    Move pick(MoveList& ml, int i) {
        for (;;) {
            int b = i;
            for (int j = i + 1; j < ml.n; j++) if (ml.s[j] > ml.s[b]) b = j;
            std::swap(ml.m[i], ml.m[b]); std::swap(ml.s[i], ml.s[b]);
            if (ml.s[i] >= GOODCAP && ml.s[i] < TT_SCORE && !pos.see_ge(ml.m[i], -20)) { ml.s[i] -= 2 * GOODCAP; continue; }
            return ml.m[i];
        }
    }
    int qsearch(int alpha, int beta, Stack* ss);
    int search(int alpha, int beta, int depth, Stack* ss, bool cutNode);
    void iterate();
};

int Worker::qsearch(int alpha, int beta, Stack* ss) {
    const int ply = ss->ply;
    const bool pvNode = beta - alpha > 1;
    pvLen[ply] = ply;
    nodes++;
    if (ply > selDepth) selDepth = ply;
    if (stopFlag.load(std::memory_order_relaxed)) return 0;
    if (pos.is_draw()) return 0;
    if (ply >= MAXPLY - 1) return pos.checkers ? 0 : pos.evaluate();
    const bool inCheck = pos.checkers != 0;
    TTEntry e; bool ttHit = tt.probe(pos.key, e);
    int ttScore = ttHit ? score_from_tt(e.score, ply) : VALUE_NONE;
    Move ttMove = ttHit ? e.move : MOVE_NONE;
    if (!pvNode && ttHit && ((e.genBound & 3) & (ttScore >= beta ? B_LOWER : B_UPPER))) return ttScore;
    int best, futBase = -VALUE_INF, staticEval = VALUE_NONE, rawEval = VALUE_NONE;
    if (inCheck) best = -VALUE_INF;
    else {
        rawEval = ttHit && e.eval != VALUE_NONE ? e.eval : pos.evaluate();
        staticEval = corrected(rawEval);
        best = staticEval;
        if (ttHit && ((e.genBound & 3) & (ttScore > best ? B_LOWER : B_UPPER))) best = ttScore;
        if (best >= beta) {
            if (!ttHit) tt.store(pos.key, MOVE_NONE, score_to_tt(best, ply), rawEval, 0, B_LOWER);
            return best;
        }
        if (best > alpha) alpha = best;
        futBase = best + 160;
    }
    MoveList ml; gen_moves(pos, ml, !inCheck);
    score_moves(ml, ttMove, ss);
    U64 pin = pos.pinned();
    Move bestMove = MOVE_NONE; int moves = 0;
    for (int i = 0; i < ml.n; i++) {
        Move m = pick(ml, i);
        if (!pos.legal(m, pin)) continue;
        moves++;
        if (!inCheck) {
            if (ml.s[i] < 0) break;  // losing captures come last
            if (!is_promo(m)) {
                int fv = futBase + seeVal[mflag(m) == F_EP ? PAWN : pos.board[mto(m)] % 6];
                if (fv <= alpha) { if (fv > best) best = fv; continue; }
            }
        } else if (best > -VALUE_MATE_BOUND && !is_cap(m) && moves > 3) {
            if (!pos.see_ge(m, 0)) continue;
        }
        int pc = pos.board[mfrom(m)];
        ss->move = m; ss->pc = pc; ss->cont = contHist[pc][mto(m)];
        pos.make(m);
        int v = -qsearch(-beta, -alpha, ss + 1);
        pos.unmake(m);
        if (stopFlag.load(std::memory_order_relaxed)) return 0;
        if (v > best) {
            best = v;
            if (v > alpha) { bestMove = m; alpha = v; if (v >= beta) break; }
        }
    }
    if (inCheck && moves == 0) return -VALUE_MATE + ply;
    tt.store(pos.key, bestMove, score_to_tt(best, ply), rawEval, 0, best >= beta ? B_LOWER : B_UPPER);
    return best;
}

int Worker::search(int alpha, int beta, int depth, Stack* ss, bool cutNode) {
    if (depth <= 0) return qsearch(alpha, beta, ss);
    const int ply = ss->ply;
    const bool root = ply == 0, pvNode = beta - alpha > 1;
    pvLen[ply] = ply;
    if ((++nodes & 1023) == 0) check_time();
    if (stopFlag.load(std::memory_order_relaxed)) return 0;
    if (ply > selDepth) selDepth = ply;
    if (!root) {
        if (pos.is_draw()) return 0;
        if (ply >= MAXPLY - 1) return pos.checkers ? 0 : pos.evaluate();
        alpha = std::max(alpha, -VALUE_MATE + ply); beta = std::min(beta, VALUE_MATE - ply - 1);
        if (alpha >= beta) return alpha;
    }
    const bool inCheck = pos.checkers != 0;
    const Move excluded = ss->excluded;
    const int us = pos.stm;
    TTEntry e; bool ttHit = !excluded && tt.probe(pos.key, e);
    int ttScore = ttHit ? score_from_tt(e.score, ply) : VALUE_NONE;
    Move ttMove = ttHit ? e.move : MOVE_NONE;
    int ttDepth = ttHit ? e.depth : -1, ttBound = ttHit ? (e.genBound & 3) : 0;
    if (!pvNode && ttHit && ttDepth >= depth && pos.half < 90 && (ttBound & (ttScore >= beta ? B_LOWER : B_UPPER))) return ttScore;

    int staticEval = VALUE_NONE, eval = VALUE_NONE, rawEval = VALUE_NONE;
    bool improving = false;
    if (!inCheck) {
        rawEval = ttHit && e.eval != VALUE_NONE ? e.eval : pos.evaluate();
        staticEval = corrected(rawEval);
        eval = staticEval;
        if (ttHit && (ttBound & (ttScore > eval ? B_LOWER : B_UPPER))) eval = ttScore;
        int prev = (ss - 2)->staticEval;
        if (prev == VALUE_NONE) prev = (ss - 4)->staticEval;
        improving = prev == VALUE_NONE || staticEval > prev;
    }
    ss->staticEval = staticEval;
    (ss + 1)->killers[0] = (ss + 1)->killers[1] = MOVE_NONE;
    (ss + 1)->excluded = MOVE_NONE;

    if (!pvNode && !inCheck && !excluded) {
        if (depth <= 2 && eval + 350 * depth < alpha) {
            int v = qsearch(alpha - 1, alpha, ss);
            if (v < alpha) return v;
        }
        if (depth <= 9 && eval - 60 * (depth - improving) >= beta && eval < VALUE_MATE_BOUND && beta > -VALUE_MATE_BOUND)
            return (eval + beta) / 2;
        if (depth >= 3 && (ss - 1)->move != MOVE_NULL && eval >= beta && staticEval + 20 * depth - 150 >= beta
            && pos.has_non_pawn(us) && ply >= nmpMinPly && beta > -VALUE_MATE_BOUND) {
            int R = 4 + depth / 4 + std::min((eval - beta) / 200, 3);
            ss->move = MOVE_NULL; ss->pc = NO_PIECE; ss->cont = contHist[12][0];
            pos.make_null();
            int v = -search(-beta, -beta + 1, depth - R, ss + 1, !cutNode);
            pos.unmake_null();
            if (stopFlag.load(std::memory_order_relaxed)) return 0;
            if (v >= beta) {
                if (v >= VALUE_MATE_BOUND) v = beta;
                if (nmpMinPly || depth < 14) return v;
                nmpMinPly = ply + 3 * (depth - R) / 4;
                int v2 = search(beta - 1, beta, depth - R, ss, false);
                nmpMinPly = 0;
                if (v2 >= beta) return v;
            }
        }
        // shallow verification of a capture that should win far more than beta
        int pcBeta = beta + 180;
        if (depth >= 5 && std::abs(beta) < VALUE_MATE_BOUND && !(ttHit && ttDepth >= depth - 3 && ttScore < pcBeta)) {
            MoveList cl; gen_moves(pos, cl, true);
            score_moves(cl, MOVE_NONE, ss);
            U64 pin = pos.pinned();
            for (int i = 0; i < cl.n; i++) {
                Move m = pick(cl, i);
                if (cl.s[i] < 0) break;
                if (!pos.legal(m, pin) || !pos.see_ge(m, pcBeta - staticEval)) continue;
                int pc = pos.board[mfrom(m)];
                ss->move = m; ss->pc = pc; ss->cont = contHist[pc][mto(m)];
                pos.make(m);
                int v = -qsearch(-pcBeta, -pcBeta + 1, ss + 1);
                if (v >= pcBeta) v = -search(-pcBeta, -pcBeta + 1, depth - 4, ss + 1, !cutNode);
                pos.unmake(m);
                if (stopFlag.load(std::memory_order_relaxed)) return 0;
                if (v >= pcBeta) {
                    tt.store(pos.key, m, score_to_tt(v, ply), rawEval, depth - 3, B_LOWER);
                    return v;
                }
            }
        }
    }
    if (depth >= 4 && !ttMove && !excluded && (pvNode || cutNode)) depth--;

    MoveList ml; gen_moves(pos, ml, false);
    score_moves(ml, ttMove, ss);
    U64 pin = pos.pinned();
    int bestScore = -VALUE_INF, moveCount = 0, nq = 0, nc = 0;
    Move bestMove = MOVE_NONE, quiets[64], caps[32];
    bool skipQuiets = false;
    Position::CheckInfo ci; pos.check_info(ci);
    Move cm = (ss - 1)->move != MOVE_NONE && (ss - 1)->move != MOVE_NULL ? counter[(ss - 1)->pc][mto((ss - 1)->move)] : MOVE_NONE;
    const int origAlpha = alpha;

    for (int i = 0; i < ml.n; i++) {
        Move m = pick(ml, i);
        if (m == excluded) continue;
        if (!pos.legal(m, pin)) continue;
        const bool quiet = !is_cap(m) && !is_promo(m);
        const bool checkMove = pos.gives_check(m, ci);
        if (quiet && skipQuiets && !checkMove) continue;
        moveCount++;
        const int pc = pos.board[mfrom(m)], to = mto(m);
        const int hist = quiet ? quiet_hist(ss, us, m, pc) : 0;
        if (!root && bestScore > -VALUE_MATE_BOUND && pos.has_non_pawn(us)) {
            int lmrD = std::max(0, depth - 1 - lmrTable[std::min(depth, 63)][std::min(moveCount, 63)]);
            if (quiet) {
                if (!checkMove) {
                    if (moveCount >= (3 + depth * depth) / (2 - improving)) { skipQuiets = true; continue; }
                    if (!inCheck && lmrD <= 8 && staticEval + 100 + 85 * lmrD <= alpha) { skipQuiets = true; continue; }
                    if (lmrD <= 4 && hist < -3500 * depth) continue;
                }
                if (lmrD <= 8 && !pos.see_ge(m, -25 * lmrD * lmrD)) continue;
            } else if (depth <= 7 && ml.s[i] < 0 && !pos.see_ge(m, -100 * depth)) continue;
        }
        int ext = 0;
        if (!root && depth >= 7 && m == ttMove && ttDepth >= depth - 3 && (ttBound & B_LOWER) && std::abs(ttScore) < VALUE_MATE_BOUND
            && ply < 2 * rootDepth) {
            int sBeta = ttScore - 2 * depth, sDepth = (depth - 1) / 2;
            ss->excluded = m;
            int v = search(sBeta - 1, sBeta, sDepth, ss, cutNode);
            ss->excluded = MOVE_NONE;
            if (stopFlag.load(std::memory_order_relaxed)) return 0;
            if (v < sBeta) { ext = 1; if (!pvNode && v < sBeta - 25 && ss->dext < 6) ext = 2; }
            else if (sBeta >= beta) return sBeta;
            else if (ttScore >= beta) ext = -1;
            else if (cutNode) ext = -1;
        }
        ss->dext = (ply > 0 ? (ss - 1)->dext : 0) + (ext >= 2);
        ss->move = m; ss->pc = pc; ss->cont = contHist[pc][to];
        pos.make(m);
        const bool givesCheck = pos.checkers != 0;
        int newDepth = depth - 1 + ext;
        int v;
        if (depth >= 3 && moveCount > 1 + 2 * root) {
            int r = lmrTable[std::min(depth, 63)][std::min(moveCount, 63)];
            if (quiet) {
                r -= std::max(-2, std::min(2, hist / 6000));
                if (m == ss->killers[0] || m == ss->killers[1] || m == cm) r--;
                if (!improving) r++;
            } else {
                r = ml.s[i] < 0 ? r - 1 : r / 2;
            }
            if (cutNode) r++;
            if (pvNode) r--;
            if (givesCheck) r--;
            if (inCheck) r--;
            int d = std::max(1, std::min(newDepth, newDepth - r));
            v = -search(-alpha - 1, -alpha, d, ss + 1, true);
            if (v > alpha && d < newDepth) v = -search(-alpha - 1, -alpha, newDepth, ss + 1, !cutNode);
        } else if (!pvNode || moveCount > 1) {
            v = -search(-alpha - 1, -alpha, newDepth, ss + 1, !cutNode);
        } else v = alpha + 1;
        if (pvNode && (moveCount == 1 || (v > alpha && (root || v < beta)))) v = -search(-beta, -alpha, newDepth, ss + 1, false);
        pos.unmake(m);
        if (stopFlag.load(std::memory_order_relaxed)) return 0;
        if (v > bestScore) {
            bestScore = v;
            if (v > alpha) {
                bestMove = m; alpha = v;
                if (pvNode) {
                    pv[ply][ply] = m;
                    int len = pvLen[ply + 1];
                    for (int j = ply + 1; j < len; j++) pv[ply][j] = pv[ply + 1][j];
                    pvLen[ply] = std::max(len, ply + 1);
                }
                if (root) { rootBest = m; rootScore = v; }
                if (v >= beta) break;
            }
        }
        if (m != bestMove) {
            if (quiet) { if (nq < 64) quiets[nq++] = m; }
            else if (nc < 32) caps[nc++] = m;
        }
    }
    if (moveCount == 0) return excluded ? alpha : (inCheck ? -VALUE_MATE + ply : 0);
    if (bestMove) {
        int bonus = std::min(170 * depth - 50, 1800);
        if (!is_cap(bestMove) && !is_promo(bestMove)) {
            if (ss->killers[0] != bestMove) { ss->killers[1] = ss->killers[0]; ss->killers[0] = bestMove; }
            if ((ss - 1)->move != MOVE_NONE && (ss - 1)->move != MOVE_NULL) counter[(ss - 1)->pc][mto((ss - 1)->move)] = bestMove;
            int pc = pos.board[mfrom(bestMove)], to = mto(bestMove);
            hist_update(butterfly[us][bestMove & 4095], bonus);
            hist_update((ss - 1)->cont[pc][to], bonus); hist_update((ss - 2)->cont[pc][to], bonus);
            for (int j = 0; j < nq; j++) {
                Move q = quiets[j]; int qpc = pos.board[mfrom(q)], qto = mto(q);
                hist_update(butterfly[us][q & 4095], -bonus);
                hist_update((ss - 1)->cont[qpc][qto], -bonus); hist_update((ss - 2)->cont[qpc][qto], -bonus);
            }
        } else if (is_cap(bestMove)) {
            int victim = mflag(bestMove) == F_EP ? PAWN : pos.board[mto(bestMove)] % 6;
            hist_update(captHist[pos.board[mfrom(bestMove)]][mto(bestMove)][victim], bonus);
        }
        for (int j = 0; j < nc; j++) {
            Move c = caps[j]; if (!is_cap(c)) continue;
            int victim = mflag(c) == F_EP ? PAWN : pos.board[mto(c)] % 6;
            hist_update(captHist[pos.board[mfrom(c)]][mto(c)][victim], -bonus);
        }
    }
    if (!excluded) {
        const int bound = bestScore >= beta ? B_LOWER : (pvNode && alpha > origAlpha ? B_EXACT : B_UPPER);
        tt.store(pos.key, bestMove, score_to_tt(bestScore, ply), rawEval, depth, bound);
        if (!inCheck && !(bestMove && (is_cap(bestMove) || is_promo(bestMove))) && std::abs(bestScore) < VALUE_MATE_BOUND
            && !(bound == B_LOWER && bestScore <= staticEval) && !(bound == B_UPPER && bestScore >= staticEval))
            corr_update(bestScore - staticEval, depth);
    }
    return bestScore;
}

static void print_info(Worker& w, int depth, int score) {
    int64_t ms = elapsed_ms();
    U64 total = 0; for (Worker* x : workers) total += x->nodes;
    std::ostringstream o;
    o << "info depth " << depth << " seldepth " << w.selDepth << " score ";
    if (std::abs(score) >= VALUE_MATE_BOUND) o << "mate " << (score > 0 ? (VALUE_MATE - score + 1) / 2 : -(VALUE_MATE + score) / 2);
    else o << "cp " << score;
    o << " nodes " << total << " nps " << (total * 1000 / (U64)std::max<int64_t>(ms, 1)) << " time " << ms << " pv";
    for (int i = 0; i < w.pvLen[0]; i++) o << ' ' << move_str(w.pv[0][i]);
    o << "\n";
    std::cout << o.str() << std::flush;
}

void Worker::iterate() {
    for (int i = 0; i < MAXPLY + 12; i++) {
        stack[i].ply = i - 6; stack[i].move = MOVE_NONE; stack[i].excluded = MOVE_NONE; stack[i].killers[0] = stack[i].killers[1] = MOVE_NONE;
        stack[i].staticEval = VALUE_NONE; stack[i].pc = NO_PIECE; stack[i].dext = 0; stack[i].cont = contHist[12][0];
    }
    Stack* ss = stack + 6;
    nodes = 0; completedDepth = 0; nmpMinPly = 0; pvLen[0] = 0;
    int prevScore = 0, stability = 0; Move lastBest = MOVE_NONE;
    for (int depth = 1; depth <= limits.depth; depth++) {
        if (id > 0 && depth > 4 && ((depth + id) % (2 + id % 3)) == 0) continue;  // helpers skip some depths
        rootDepth = depth; selDepth = 0;
        int delta = 14, alpha = -VALUE_INF, beta = VALUE_INF, score = 0;
        if (depth >= 5) { alpha = std::max(prevScore - delta, -VALUE_INF); beta = std::min(prevScore + delta, VALUE_INF); }
        for (;;) {
            score = search(alpha, beta, depth, ss, false);
            if (stopFlag.load(std::memory_order_relaxed)) break;
            if (score <= alpha) { beta = (alpha + beta) / 2; alpha = std::max(score - delta, -VALUE_INF); }
            else if (score >= beta) beta = std::min(score + delta, VALUE_INF);
            else break;
            delta += delta / 2 + 4;
        }
        if (stopFlag.load(std::memory_order_relaxed)) break;
        completedDepth = depth;
        if (id == 0) {
            print_info(*this, depth, score);
            if (limits.useTime) {
                stability = (rootBest == lastBest) ? stability + 1 : 0;
                double f = stability >= 7 ? 0.55 : stability >= 4 ? 0.75 : stability >= 2 ? 0.95 : 1.25;
                if (score < prevScore - 25) f *= 1.3;
                if (elapsed_ms() > limits.softMs * f) break;
            }
        }
        lastBest = rootBest; prevScore = score;
        if (std::abs(score) >= VALUE_MATE - 2 * depth && depth > 12) break;
    }
}

// ---------------------------------------------------------------- threads and UCI
static int numThreads = 1;
static void ensure_workers() {
    while ((int)workers.size() < numThreads) {
        Worker* w = new Worker(); w->id = (int)workers.size(); w->clear_history(); w->pos.clear();
        workers.push_back(w);
    }
}
static void* helper_main(void* arg) { ((Worker*)arg)->iterate(); return nullptr; }

static pthread_t searchThread; static bool searching = false;

static void* think(void*) {
    Worker* main = workers[0];
    MoveList ml; gen_moves(main->pos, ml, false);
    U64 pin = main->pos.pinned();
    Move first = MOVE_NONE; int nLegal = 0;
    for (int i = 0; i < ml.n; i++) if (main->pos.legal(ml.m[i], pin)) { if (!nLegal) first = ml.m[i]; nLegal++; }
    main->rootBest = first; main->rootScore = 0;
    if (nLegal == 0) { std::cout << "bestmove 0000\n" << std::flush; return nullptr; }
    if (nLegal == 1 && limits.useTime) { limits.softMs = std::min<int64_t>(limits.softMs, 20); limits.hardMs = std::min<int64_t>(limits.hardMs, 40); }
    tt.new_search();
    std::vector<pthread_t> th;
    pthread_attr_t attr; pthread_attr_init(&attr); pthread_attr_setstacksize(&attr, 16u << 20);
    for (int i = 1; i < numThreads; i++) {
        Worker* w = workers[i];
        memcpy((void*)&w->pos, (void*)&main->pos, sizeof(Position));
        w->rootBest = first;
        pthread_t t; pthread_create(&t, &attr, helper_main, w); th.push_back(t);
    }
    main->iterate();
    stopFlag = true;
    for (pthread_t t : th) pthread_join(t, nullptr);
    pthread_attr_destroy(&attr);
    std::cout << "bestmove " << move_str(main->rootBest) << "\n" << std::flush;
    return nullptr;
}
static void wait_search() { if (searching) { pthread_join(searchThread, nullptr); searching = false; } }

static Move parse_move(Position& p, const std::string& s) {
    MoveList ml; gen_moves(p, ml, false);
    U64 pin = p.pinned();
    for (int i = 0; i < ml.n; i++) if (move_str(ml.m[i]) == s && p.legal(ml.m[i], pin)) return ml.m[i];
    return MOVE_NONE;
}
static const char* START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

int main() {
    init_tables(); init_zobrist(); init_net(); init_search_tables();
    tt.resize(64);
    ensure_workers();
    workers[0]->pos.set_fen(START_FEN);
    std::string line;
    while (std::getline(std::cin, line)) {
        std::istringstream ss(line); std::string cmd; ss >> cmd;
        if (cmd == "uci") {
            std::cout << "id name HandNet 1\nid author handnet\n"
                      << "option name Threads type spin default 1 min 1 max 8\n"
                      << "option name Hash type spin default 64 min 1 max 1024\n"
                      << "uciok\n" << std::flush;
        } else if (cmd == "isready") std::cout << "readyok\n" << std::flush;
        else if (cmd == "setoption") {
            stopFlag = true; wait_search();
            std::string w, name, value; ss >> w >> name;
            while (ss >> w && w != "value") name += " " + w;
            ss >> value;
            if (name == "Threads") { numThreads = std::max(1, std::min(8, atoi(value.c_str()))); ensure_workers(); }
            else if (name == "Hash") tt.resize((size_t)std::max(1, std::min(1024, atoi(value.c_str()))));
        } else if (cmd == "ucinewgame") {
            stopFlag = true; wait_search();
            tt.clear(); for (Worker* w : workers) w->clear_history();
        } else if (cmd == "position") {
            stopFlag = true; wait_search();
            Position& p = workers[0]->pos;
            std::string w; ss >> w;
            if (w == "startpos") { p.set_fen(START_FEN); ss >> w; }
            else if (w == "fen") {
                std::string fen;
                while (ss >> w && w != "moves") fen += w + " ";
                p.set_fen(fen);
            }
            if (w == "moves") {
                while (ss >> w) {
                    Move m = parse_move(p, w);
                    if (!m) break;
                    p.make(m);
                    p.flush();
                    if (p.half == 0) { p.gamePly = 0; p.applied = 0; p.keys[0] = p.key; }
                    if (p.gamePly > MAXHIST - MAXPLY - 20) {  // keep the reversible tail only
                        int keep = std::min(p.gamePly, 110), base = p.gamePly - keep;
                        for (int i = 0; i <= keep; i++) p.keys[i] = p.keys[base + i];
                        p.gamePly = keep; p.applied = keep;
                    }
                }
            }
        } else if (cmd == "go") {
            stopFlag = true; wait_search();
            Position& p = workers[0]->pos;
            int64_t wtime = -1, btime = -1, winc = 0, binc = 0, movetime = -1; int mtg = 0;
            limits = Limits();
            std::string w;
            while (ss >> w) {
                if (w == "wtime") ss >> wtime; else if (w == "btime") ss >> btime;
                else if (w == "winc") ss >> winc; else if (w == "binc") ss >> binc;
                else if (w == "movestogo") ss >> mtg; else if (w == "movetime") ss >> movetime;
                else if (w == "depth") { int d; ss >> d; limits.depth = std::max(1, std::min(d, MAXPLY - 2)); }
                else if (w == "nodes") ss >> limits.nodes;
            }
            int64_t t = p.stm == WHITE ? wtime : btime, inc = p.stm == WHITE ? winc : binc;
            if (movetime > 0) { limits.useTime = true; limits.softMs = limits.hardMs = std::max<int64_t>(1, movetime - 15); }
            else if (t >= 0) {
                limits.useTime = true;
                int64_t avail = std::max<int64_t>(1, t - 40);
                double soft = mtg > 0 ? (double)avail / std::min(mtg + 1, 30) + inc * 0.7 : (double)avail / 18.0 + inc * 0.75;
                double hard = std::min((double)avail * 0.22, soft * 3.5);
                if (mtg == 1) hard = std::min(hard, (double)avail * 0.5);
                limits.softMs = std::max<int64_t>(1, std::min<int64_t>((int64_t)soft, avail / 3));
                limits.hardMs = std::max<int64_t>(2, (int64_t)hard);
            }
            startTime = std::chrono::steady_clock::now();
            stopFlag = false;
            pthread_attr_t attr; pthread_attr_init(&attr); pthread_attr_setstacksize(&attr, 16u << 20);
            pthread_create(&searchThread, &attr, think, nullptr);
            pthread_attr_destroy(&attr);
            searching = true;
        } else if (cmd == "stop") { stopFlag = true; wait_search(); }
        else if (cmd == "quit") { stopFlag = true; wait_search(); break; }
        else if (cmd == "perft") {
            int d; ss >> d;
            auto t0 = std::chrono::steady_clock::now();
            U64 n = perft(workers[0]->pos, d);
            auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - t0).count();
            std::cout << "perft " << d << " = " << n << " (" << ms << " ms)\n" << std::flush;
        } else if (cmd == "nettest") {
            int d; ss >> d; U64 bad = 0;
            U64 n = nettest(workers[0]->pos, d, bad);
            std::cout << "nettest nodes " << n << " mismatches " << bad << "\n" << std::flush;
        } else if (cmd == "eval") {
            Position& p = workers[0]->pos;
            std::cout << "eval " << p.evaluate() << " scratch " << p.evaluate_scratch() << " phase " << p.phase
                      << " psqM " << p.psqM << " psqE " << p.psqE << " hidM " << p.smg / ACT_ONE << " hidE " << p.seg / ACT_ONE
                      << " dW " << p.sk[0] << " dB " << p.sk[1] << " l2W " << layer2(p.sk[0]) << " l2B " << layer2(p.sk[1]) << "\n" << std::flush;
        } else if (cmd == "speed") {
            Position& p = workers[0]->pos;
            auto t0 = std::chrono::steady_clock::now();
            long sum = 0;
            for (int i = 0; i < 1000000; i++) { sum += p.evaluate(); p.psqM ^= (int)(sum & 0); }
            auto t1 = std::chrono::steady_clock::now();
            MoveList ml; gen_moves(p, ml, false); U64 pin = p.pinned(); int cnt = 0;
            for (int rep = 0; rep < 20000; rep++) for (int i = 0; i < ml.n; i++) if (p.legal(ml.m[i], pin)) { p.make(ml.m[i]); p.unmake(ml.m[i]); cnt++; }
            auto t2 = std::chrono::steady_clock::now();
            for (int rep = 0; rep < 200000; rep++) { gen_moves(p, ml, false); sum += ml.n; }
            auto t3 = std::chrono::steady_clock::now();
            auto ns = [](std::chrono::steady_clock::time_point a, std::chrono::steady_clock::time_point b) { return (double)std::chrono::duration_cast<std::chrono::nanoseconds>(b - a).count(); };
            {
                auto a0 = std::chrono::steady_clock::now();
                for (int i = 0; i < 200000; i++) { p.dense(); sum += p.smg; }
                auto a1 = std::chrono::steady_clock::now();
                std::cout << "dense ns " << ns(a0, a1) / 2e5 << "\n";
                for (int i = 0; i < ml.n; i++) if (p.legal(ml.m[i], pin)) {
                    Move m = ml.m[i];
                    auto b0 = std::chrono::steady_clock::now();
                    for (int rep = 0; rep < 100000; rep++) { p.make(m); p.unmake(m); }
                    auto b1 = std::chrono::steady_clock::now();
                    std::cout << move_str(m) << " pc " << (int)p.board[mfrom(m)] << " ns " << ns(b0, b1) / 1e5 << "\n";
                }
            }
            std::cout << "eval ns " << ns(t0, t1) / 1e6 << " make+unmake ns " << ns(t1, t2) / cnt << " gen ns " << ns(t2, t3) / 2e5 << " " << sum << "\n" << std::flush;
        } else if (cmd == "netinfo") {
            std::cout << "hidden units " << unitCount << " blocks " << NB << " weights " << netParamCount << " stored column blocks " << w1Blk.size() << "\n" << std::flush;
        }
    }
    stopFlag = true; wait_search();
    return 0;
}
