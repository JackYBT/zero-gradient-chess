#pragma once
// =============================================================================
// PureNetV21 (RayNet v2) — 100% Pure 4-Layer Neural Network Over Raw Board Inputs
// Zero classical evaluation code or chess geometry in forward().
// All tensors are loaded strictly from weights.npz; all algebraic speedups
// (ray occupancy uniformity, pawn-only block caching, grouped branchless
// bilinear ray-attention runs, fixed-width branchless bit-parallel 1x1 conv,
// integer mobility LUT, branchless sparse Layer 4) are verified at load()
// strictly from the loaded weight matrices, with exact general fallbacks.
// =============================================================================

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <string>
#include <utility>
#include <map>
#include <vector>

namespace chess {

struct PureNetV21 {
    static constexpr int IN_DIM = 768;
    static constexpr int FEN_DIM = 6;
    static constexpr int LIN_DIM = 24;
    static constexpr int QA_LIN = 64;

    static constexpr int N_RAY = 518;
    static constexpr int C_PSQ = 16;
    static constexpr int PSQ_DIM = C_PSQ * 64; // 1024
    static constexpr int H_PSTRUCT = 512;
    static constexpr int PSTRUCT_OUT = 10;
    static constexpr int QA_PAWN = 64;

    static constexpr int K_BUCKETS = 32;
    static constexpr int H_K = 48;
    static constexpr int QA_K = 64;

    static constexpr int C_L2_PLANES = 18;
    static constexpr int C_Z_BASE = 55;
    static constexpr int C_Z_DERIVED = 22;
    static constexpr int C_Z_TOTAL = 77;
    static constexpr int C_Z_ALL = 79; // Z[77] = ~0ULL (all-1s), Z[78] = 0ULL (all-0s)
    static constexpr int C3_OUT = 92;  // 46 symmetric W/B pairs

    static constexpr int U_DIM = 162;
    static constexpr int H4_DIM = 96;

    struct SparseI8 { uint16_t row; int8_t val; uint8_t pad; };
    struct SparseI16 { uint16_t row; int16_t val; };
    struct SparseF32 { uint16_t col; uint16_t pad; float val; };
    struct SparseOutLin { uint16_t col; uint16_t pad; float w0; float w1; };

    // Grouped branchless Layer-2 bilinear run: all edges sharing (plane, mflag, grp) for one feature f
    struct L2RayEdge {
        uint16_t ray; // 0..517 (index into acc_ray)
        uint8_t dst;  // 0..63
        uint8_t pad;
    };
    struct L2LutGroup {
        uint64_t mask;
        uint64_t mult;
        uint32_t lut_off;
        uint8_t shift;
        uint8_t pad[3];
    };
    struct L2Run {
        uint64_t const_mask;
        int32_t ray_st;
        int32_t ray_en;
        int32_t lut_st;
        int32_t lut_en;
        uint8_t pl;
        uint8_t grp;
        uint8_t mflag;
        uint8_t pad;
    };
    struct FastW3bU {
        uint8_t p0, p1, p2, p3, n0, n1, r, pad;
        int16_t w0, w1;
    };
    struct FastW3bLin {
        uint8_t p0, p1, p2, p3, n0, n1;
        int16_t w0, w1;
    };
    struct FastW3b20 { uint8_t p0, p1; int16_t w0, w1; };
    struct FastW3b21 { uint8_t p0, p1, n0, pad; int16_t w0, w1; };
    struct H4Const2 {
        float ba, wa0, wa1, wmg, weg, wsc;
        uint16_t ca0, ca1;
    };
    struct H4Fast22 {
        float ba, wa0, wa1, bb, wb0, wb1, wmg, weg, wsc;
        uint16_t ca0, ca1, cb0, cb1;
    };
    struct PstructExtraFlat {
        uint16_t j;
        uint8_t row;
        uint8_t pad;
        int16_t val;
    };

    struct Conv1x1Row {
        uint8_t mode = 0;  // 0: general, 1: fast OR, 2: fast AND-NOT
        uint8_t n_pos = 0;
        uint8_t n_neg = 0;
        int8_t bias = 0;
        uint8_t pos_ch[16]{};
        uint8_t neg_ch[16]{};
        std::vector<std::pair<uint8_t, int8_t>> gen_terms;
    };
    struct FastAndNot {
        uint8_t p0, p1, p2, p3, n0, n1;
    };
    struct FastOr6 {
        uint8_t c0, c1, c2, c3, c4, c5;
    };

    // Layer 1A: Linear skip
    alignas(32) int32_t W_lin[IN_DIM][LIN_DIM]{};
    alignas(32) int32_t b_lin[LIN_DIM]{};

    // Layer 1B: Ray-clear
    alignas(32) int8_t b1_ray[N_RAY]{};
    bool ray_occ_uniform = false;
    bool ray_lut_valid = false;
    uint64_t ray_masks[N_RAY]{};
    std::vector<L2LutGroup> l2_lut_groups;
    std::vector<uint64_t> l2_lut_data;
    std::vector<int> sq_ray_ptr;
    std::vector<SparseI8> sq_ray_nz;
    std::vector<int> feat_ray_ptr;
    std::vector<SparseI8> feat_ray_nz;

    // Layer 1C: Pawn-only spatial + structure
    alignas(32) int8_t b1_psq[PSQ_DIM]{};
    alignas(32) int16_t b1_pstruct[H_PSTRUCT]{};
    alignas(32) int16_t W_pstruct_out[H_PSTRUCT][PSTRUCT_OUT]{};
    bool pawn_only_valid = false;
    std::vector<int> psq_col_ptr;
    std::vector<SparseI8> psq_nz;
    std::vector<int> pstruct_col_ptr;
    std::vector<SparseI16> pstruct_nz;
    std::vector<int> pstruct_extra_ptr;
    std::vector<SparseI16> pstruct_extra_nz;
    std::vector<PstructExtraFlat> pstruct_extra_flat;
    int16_t pstruct_w0[H_PSTRUCT]{};
    int16_t pstruct_w1[H_PSTRUCT]{};

    // Layer 1D: HalfKAv2_hm King-Perspective (32 x 768 x 48)
    alignas(32) int16_t b1_k[K_BUCKETS][H_K]{};
    alignas(32) int16_t W_k_out[H_K][3]{};
    alignas(32) int16_t W_k_out_mg[H_K]{};
    alignas(32) int16_t W_k_out_eg[H_K]{};
    alignas(32) int16_t W_k_out_un[H_K]{};
    std::vector<int> wk_col_ptr;
    std::vector<SparseI16> wk_nz;

    // Layer 2: Grouped Branchless Sparse Bilinear Ray-Attention + Mobility MLP
    int32_t l2_run_ptr[IN_DIM + 1]{};
    std::vector<L2Run> l2_runs;
    std::vector<L2RayEdge> l2_ray_edges;
    bool l2_piece_active[12]{};
    int8_t l2_cnt_group[C_L2_PLANES]{};
    int8_t l2_mob_slot[IN_DIM]{};
    uint8_t l2_mob_safe_ch[8]{};
    float mob_lut_mg[8][65]{};
    float mob_lut_eg[8][65]{};

    // Layer 3: Fixed-Width Branchless Bit-Parallel 1x1 Conv (with general fallback)
    uint64_t Z_const_bits[5]{};
    Conv1x1Row safe_rows[2];
    Conv1x1Row w3a_rows[C_Z_DERIVED];
    Conv1x1Row w3b_rows[C3_OUT];
    bool w3b_all_fast = false;
    bool w3b_int_fast = false;
    FastAndNot w3b_fast[C3_OUT]{};
    std::vector<FastW3bU> w3b_u_list;
    std::vector<FastW3bLin> w3b_lin_list;
    std::vector<FastW3b20> w3b_lin_20;
    std::vector<FastW3b21> w3b_lin_21;
    bool w3a_row_fast_or6[C_Z_DERIVED]{};
    FastOr6 w3a_fast_or6[C_Z_DERIVED]{};

    // Layer 4: Paired Sparse Linear Skip (with W3b fusion) + Algebraically Deduplicated GLU
    float b_out_lin[2]{};
    float w3b_lin_w0[C3_OUT]{};
    float w3b_lin_w1[C3_OUT]{};
    std::vector<SparseOutLin> out_lin_nz;

    int active_h4_cnt = 0;
    alignas(32) float b4a[H4_DIM]{};
    alignas(32) float b4b[H4_DIM]{};
    alignas(32) float W4_out[3][H4_DIM]{};
    float b4_out[3]{};
    int8_t h4_dot_src_a[H4_DIM]{}; // >=0: reuse raw_dot_a[src]; -1: compute dot_a
    uint8_t h4_b_mode[H4_DIM]{};   // 0: general, 1: zb == za (quadratic), 2: const zb = const_b[j]
    float h4_const_b[H4_DIM]{};
    int w4a_ptr[H4_DIM + 1]{};
    std::vector<SparseF32> w4a_nz;
    int w4b_ptr[H4_DIM + 1]{};
    std::vector<SparseF32> w4b_nz;
    std::vector<H4Const2> h4_const2;
    std::vector<H4Fast22> h4_fast22;

    int see_val[6] = {100, 325, 342, 505, 995, 20000};
    bool loaded = false;

    static inline int p_lsb(uint64_t& b) {
        int s = __builtin_ctzll(b);
        b &= b - 1;
        return s;
    }
    static inline int p_popcnt(uint64_t b) {
        return __builtin_popcountll(b);
    }

    static uint16_t rd_u16(const uint8_t* p) {
        return static_cast<uint16_t>(p[0]) | (static_cast<uint16_t>(p[1]) << 8);
    }
    static uint32_t rd_u32(const uint8_t* p) {
        return static_cast<uint32_t>(p[0]) | (static_cast<uint32_t>(p[1]) << 8) |
               (static_cast<uint32_t>(p[2]) << 16) | (static_cast<uint32_t>(p[3]) << 24);
    }
    static uint64_t rd_u64(const uint8_t* p) {
        return static_cast<uint64_t>(rd_u32(p)) | (static_cast<uint64_t>(rd_u32(p + 4)) << 32);
    }

    static bool parse_npy_header(const uint8_t* data, size_t len, const uint8_t*& payload, size_t& payload_sz) {
        if (len < 10) return false;
        if (data[0] != 0x93 || data[1] != 'N' || data[2] != 'U' || data[3] != 'M' ||
            data[4] != 'P' || data[5] != 'Y') return false;
        uint8_t maj = data[6];
        size_t hdr_len = 0, hdr_off = 0;
        if (maj == 1) {
            hdr_len = rd_u16(data + 8);
            hdr_off = 10;
        } else if (maj == 2 || maj == 3) {
            if (len < 12) return false;
            hdr_len = rd_u32(data + 8);
            hdr_off = 12;
        } else return false;
        if (hdr_off + hdr_len > len) return false;
        payload = data + hdr_off + hdr_len;
        payload_sz = len - (hdr_off + hdr_len);
        return true;
    }

    struct BitReader {
        const uint8_t* src;
        size_t len, pos = 0;
        uint32_t bitbuf = 0;
        int bitcnt = 0;
        BitReader(const uint8_t* s, size_t l) : src(s), len(l) {}
        bool read_bits(int n, uint32_t& out) {
            while (bitcnt < n) {
                if (pos >= len) return false;
                bitbuf |= static_cast<uint32_t>(src[pos++]) << bitcnt;
                bitcnt += 8;
            }
            out = bitbuf & ((1U << n) - 1U);
            bitbuf >>= n;
            bitcnt -= n;
            return true;
        }
        void align_byte() { bitbuf = 0; bitcnt = 0; }
    };

    struct HuffTree {
        static constexpr int MAX_BITS = 15;
        int count[MAX_BITS + 1]{};
        int sym[320]{};
        bool build(const uint8_t* lens, int n) {
            std::memset(count, 0, sizeof(count));
            for (int i = 0; i < n; ++i) {
                if (lens[i] > MAX_BITS) return false;
                count[lens[i]]++;
            }
            count[0] = 0;
            int offs[MAX_BITS + 1]{};
            for (int b = 1; b < MAX_BITS; ++b) offs[b + 1] = offs[b] + count[b];
            for (int i = 0; i < n; ++i) {
                if (lens[i]) sym[offs[lens[i]]++] = i;
            }
            return true;
        }
        bool decode(BitReader& br, int& out) const {
            int code = 0, first = 0, idx = 0;
            for (int len = 1; len <= MAX_BITS; ++len) {
                uint32_t bit = 0;
                if (!br.read_bits(1, bit)) return false;
                code |= static_cast<int>(bit);
                int c = count[len];
                if (code - c < first) {
                    out = sym[idx + (code - first)];
                    return true;
                }
                idx += c;
                first = (first + c) << 1;
                code <<= 1;
            }
            return false;
        }
    };

    static bool inflate_raw(const uint8_t* src, size_t src_len, std::vector<uint8_t>& out, size_t reserve_sz) {
        static constexpr int LEN_BASE[29] = {
            3,4,5,6,7,8,9,10,11,13,15,17,19,23,27,31,35,43,51,59,67,83,99,115,131,163,195,227,258
        };
        static constexpr int LEN_EXTRA[29] = {
            0,0,0,0,0,0,0,0,1,1,1,1,2,2,2,2,3,3,3,3,4,4,4,4,5,5,5,5,0
        };
        static constexpr int DIST_BASE[30] = {
            1,2,3,4,5,7,9,13,17,25,33,49,65,97,129,193,257,385,513,769,
            1025,1537,2049,3073,4097,6145,8193,12289,16385,24577
        };
        static constexpr int DIST_EXTRA[30] = {
            0,0,0,0,1,1,2,2,3,3,4,4,5,5,6,6,7,7,8,8,9,9,10,10,11,11,12,12,13,13
        };
        static constexpr int CLEN_ORDER[19] = {
            16,17,18,0,8,7,9,6,10,5,11,4,12,3,13,2,14,1,15
        };

        out.clear();
        if (reserve_sz > 0) out.reserve(reserve_sz);
        BitReader br(src, src_len);
        uint32_t bfinal = 0;
        do {
            uint32_t btype = 0;
            if (!br.read_bits(1, bfinal) || !br.read_bits(2, btype)) return false;
            if (btype == 0) {
                br.align_byte();
                if (br.pos + 4 > br.len) return false;
                uint16_t len = rd_u16(br.src + br.pos);
                uint16_t nlen = rd_u16(br.src + br.pos + 2);
                br.pos += 4;
                if (static_cast<uint16_t>(len ^ 0xFFFFU) != nlen) return false;
                if (br.pos + len > br.len) return false;
                out.insert(out.end(), br.src + br.pos, br.src + br.pos + len);
                br.pos += len;
            } else if (btype == 1 || btype == 2) {
                HuffTree litlen_tree, dist_tree;
                if (btype == 1) {
                    uint8_t ll[288], dl[32];
                    for (int i = 0; i <= 143; ++i) ll[i] = 8;
                    for (int i = 144; i <= 255; ++i) ll[i] = 9;
                    for (int i = 256; i <= 279; ++i) ll[i] = 7;
                    for (int i = 280; i <= 287; ++i) ll[i] = 8;
                    for (int i = 0; i < 32; ++i) dl[i] = 5;
                    if (!litlen_tree.build(ll, 288) || !dist_tree.build(dl, 32)) return false;
                } else {
                    uint32_t hlit_r = 0, hdist_r = 0, hclen_r = 0;
                    if (!br.read_bits(5, hlit_r) || !br.read_bits(5, hdist_r) || !br.read_bits(4, hclen_r)) return false;
                    int hlit = static_cast<int>(hlit_r) + 257;
                    int hdist = static_cast<int>(hdist_r) + 1;
                    int hclen = static_cast<int>(hclen_r) + 4;
                    if (hlit > 286 || hdist > 30) return false;
                    uint8_t clen[19]{};
                    for (int i = 0; i < hclen; ++i) {
                        uint32_t v = 0;
                        if (!br.read_bits(3, v)) return false;
                        clen[CLEN_ORDER[i]] = static_cast<uint8_t>(v);
                    }
                    HuffTree clen_tree;
                    if (!clen_tree.build(clen, 19)) return false;
                    uint8_t lens[320]{};
                    int total = hlit + hdist, idx = 0;
                    while (idx < total) {
                        int s = 0;
                        if (!clen_tree.decode(br, s)) return false;
                        if (s < 16) {
                            lens[idx++] = static_cast<uint8_t>(s);
                        } else if (s == 16) {
                            if (idx == 0) return false;
                            uint32_t ex = 0;
                            if (!br.read_bits(2, ex)) return false;
                            int rep = 3 + static_cast<int>(ex);
                            if (idx + rep > total) return false;
                            uint8_t prev = lens[idx - 1];
                            for (int r = 0; r < rep; ++r) lens[idx++] = prev;
                        } else if (s == 17) {
                            uint32_t ex = 0;
                            if (!br.read_bits(3, ex)) return false;
                            int rep = 3 + static_cast<int>(ex);
                            if (idx + rep > total) return false;
                            for (int r = 0; r < rep; ++r) lens[idx++] = 0;
                        } else if (s == 18) {
                            uint32_t ex = 0;
                            if (!br.read_bits(7, ex)) return false;
                            int rep = 11 + static_cast<int>(ex);
                            if (idx + rep > total) return false;
                            for (int r = 0; r < rep; ++r) lens[idx++] = 0;
                        } else return false;
                    }
                    if (!litlen_tree.build(lens, hlit) || !dist_tree.build(lens + hlit, hdist)) return false;
                }
                while (true) {
                    int s = 0;
                    if (!litlen_tree.decode(br, s)) return false;
                    if (s < 256) {
                        out.push_back(static_cast<uint8_t>(s));
                    } else if (s == 256) {
                        break;
                    } else if (s <= 285) {
                        int li = s - 257;
                        uint32_t le = 0;
                        if (!br.read_bits(LEN_EXTRA[li], le)) return false;
                        int length = LEN_BASE[li] + static_cast<int>(le);
                        int ds = 0;
                        if (!dist_tree.decode(br, ds) || ds >= 30) return false;
                        uint32_t de = 0;
                        if (!br.read_bits(DIST_EXTRA[ds], de)) return false;
                        size_t dist = static_cast<size_t>(DIST_BASE[ds] + static_cast<int>(de));
                        if (dist == 0 || dist > out.size()) return false;
                        size_t start = out.size() - dist;
                        out.reserve(out.size() + static_cast<size_t>(length));
                        for (int k = 0; k < length; ++k) out.push_back(out[start + static_cast<size_t>(k)]);
                    } else return false;
                }
            } else return false;
        } while (!bfinal);
        return true;
    }

    static Conv1x1Row compile_conv1x1(const int8_t* row, int n_in, int8_t bias) {
        Conv1x1Row r;
        r.bias = bias;
        bool all_pm1 = true, all_p1 = true;
        int np = 0, nn = 0;
        for (int c = 0; c < n_in; ++c) {
            int8_t w = row[c];
            if (w == 0) continue;
            r.gen_terms.push_back({static_cast<uint8_t>(c), w});
            if (w == 1) {
                if (np < 16) r.pos_ch[np] = static_cast<uint8_t>(c);
                ++np;
            } else if (w == -1) {
                all_p1 = false;
                if (nn < 16) r.neg_ch[nn] = static_cast<uint8_t>(c);
                ++nn;
            } else {
                all_pm1 = false;
                all_p1 = false;
            }
        }
        if (all_p1 && bias == 0 && np > 0 && np <= 16) {
            r.mode = 1; r.n_pos = static_cast<uint8_t>(np);
        } else if (all_pm1 && bias == 1 - np && np <= 16 && nn <= 16) {
            r.mode = 2; r.n_pos = static_cast<uint8_t>(np); r.n_neg = static_cast<uint8_t>(nn);
        } else {
            r.mode = 0;
        }
        return r;
    }

    static inline uint64_t eval_conv1x1(const Conv1x1Row& r, const uint64_t* Z) {
        if (__builtin_expect(r.mode == 2, 1)) {
            uint64_t m = ~0ULL;
            for (int i = 0; i < r.n_pos; ++i) m &= Z[r.pos_ch[i]];
            for (int i = 0; i < r.n_neg; ++i) m &= ~Z[r.neg_ch[i]];
            return m;
        } else if (r.mode == 1) {
            uint64_t m = 0ULL;
            for (int i = 0; i < r.n_pos; ++i) m |= Z[r.pos_ch[i]];
            return m;
        } else {
            uint64_t out = 0ULL;
            for (int sq = 0; sq < 64; ++sq) {
                int s = r.bias;
                for (const auto& t : r.gen_terms) {
                    if ((Z[t.first] >> sq) & 1ULL) s += t.second;
                }
                if (s > 0) out |= (1ULL << sq);
            }
            return out;
        }
    }

    static uint64_t sm64(uint64_t& s) {
        uint64_t z = (s += 0x9E3779B97F4A7C15ULL);
        z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
        z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
        return z ^ (z >> 31);
    }

    static bool find_mask_magic(uint64_t mask, uint64_t& out_mult, uint8_t& out_shift) {
        int k = p_popcnt(mask);
        if (k == 0) { out_mult = 0; out_shift = 63; return true; }
        if (k > 6) return false;
        const int n_sub = 1 << k;
        uint64_t subs[64];
        {
            uint64_t sub = 0;
            for (int i = 0; i < n_sub; ++i) { subs[i] = sub; sub = (sub - mask) & mask; }
        }
        auto test64 = [&](uint64_t mult, int sh) -> bool {
            uint64_t used = 0;
            for (int i = 0; i < n_sub; ++i) {
                uint64_t bit = 1ULL << ((subs[i] * mult) >> sh);
                if (used & bit) return false;
                used |= bit;
            }
            return true;
        };
        auto test128 = [&](uint64_t mult, int sh) -> bool {
            uint64_t u0 = 0, u1 = 0;
            for (int i = 0; i < n_sub; ++i) {
                uint32_t idx = static_cast<uint32_t>((subs[i] * mult) >> sh);
                if (idx < 64) { uint64_t b = 1ULL << idx; if (u0 & b) return false; u0 |= b; }
                else { uint64_t b = 1ULL << (idx - 64); if (u1 & b) return false; u1 |= b; }
            }
            return true;
        };
        const int sh0 = 64 - k;
        for (int s = 0; s < 64; ++s) {
            if (test64(1ULL << s, sh0)) { out_mult = 1ULL << s; out_shift = static_cast<uint8_t>(sh0); return true; }
        }
        uint64_t rng = mask ^ 0xA5A55A5AF00DCAFEULL;
        for (int it = 0; it < 6000; ++it) {
            uint64_t m = (it & 3) == 0 ? (sm64(rng) & sm64(rng) & sm64(rng))
                       : (it & 3) == 1 ? (sm64(rng) & sm64(rng)) : sm64(rng);
            if (test64(m, sh0)) { out_mult = m; out_shift = static_cast<uint8_t>(sh0); return true; }
        }
        const int sh1 = 63 - k;
        for (int it = 0; it < 4000; ++it) {
            uint64_t m = (it & 1) ? (sm64(rng) & sm64(rng)) : sm64(rng);
            if (test128(m, sh1)) { out_mult = m; out_shift = static_cast<uint8_t>(sh1); return true; }
        }
        return false;
    }

    bool load(const std::string& path) {
        std::ifstream f(path, std::ios::binary | std::ios::ate);
        if (!f) return false;
        std::streamsize sz = f.tellg();
        if (sz <= 0) return false;
        f.seekg(0, std::ios::beg);
        std::vector<uint8_t> buf(static_cast<size_t>(sz));
        if (!f.read(reinterpret_cast<char*>(buf.data()), sz)) return false;

        std::vector<int8_t> W1_ray_raw, W1_psq_raw;
        std::vector<int16_t> W1_pstruct_raw, W1_k_raw;
        int32_t l2_ptr_raw[IN_DIM + 1]{};
        std::vector<uint8_t> l2_dst_raw, l2_plane_raw, l2_mflag_raw;
        std::vector<uint16_t> l2_ray_raw;
        float W_mob_1[8][3]{}, b_mob_1[8][3]{}, W_mob_mg[8][3]{}, b_mob_mg[8]{}, W_mob_eg[8][3]{}, b_mob_eg[8]{};
        uint8_t Z_const_raw[5][64]{};
        int8_t W_safe_raw[2][28]{}, b_safe_raw[2]{};
        int8_t W3a_raw[C_Z_DERIVED][C_Z_BASE]{}, b3a_raw[C_Z_DERIVED]{};
        int8_t W3b_raw[C3_OUT][C_Z_TOTAL]{}, b3b_raw[C3_OUT]{};
        float W_out_lin_raw[2][U_DIM]{};
        float W4a_raw[H4_DIM][U_DIM]{}, b4a_raw[H4_DIM]{};
        float W4b_raw[H4_DIM][U_DIM]{}, b4b_raw[H4_DIM]{};
        float W4_out_raw[3][H4_DIM]{};

        uint64_t got_mask = 0;
        auto mark = [&](int bit) { got_mask |= (1ULL << bit); };

        size_t pos = 0;
        std::vector<uint8_t> inflated;
        while (pos + 30 <= buf.size()) {
            uint32_t sig = rd_u32(buf.data() + pos);
            if (sig != 0x04034B50U) break;
            uint16_t method = rd_u16(buf.data() + pos + 8);
            uint64_t comp_sz = rd_u32(buf.data() + pos + 18);
            uint64_t uncomp_sz = rd_u32(buf.data() + pos + 22);
            uint16_t name_len = rd_u16(buf.data() + pos + 26);
            uint16_t extra_len = rd_u16(buf.data() + pos + 28);
            if (method != 0 && method != 8) return false;
            if (pos + 30 + name_len + extra_len > buf.size()) return false;
            std::string name(reinterpret_cast<const char*>(buf.data() + pos + 30), name_len);
            size_t data_off = pos + 30 + name_len + extra_len;
            if ((comp_sz == 0xFFFFFFFFU || uncomp_sz == 0xFFFFFFFFU) && extra_len >= 4) {
                size_t ep = pos + 30 + name_len, ep_end = ep + extra_len;
                while (ep + 4 <= ep_end) {
                    uint16_t hid = rd_u16(buf.data() + ep), hsz = rd_u16(buf.data() + ep + 2);
                    ep += 4;
                    if (hid == 0x0001 && ep + hsz <= ep_end) {
                        size_t o = ep;
                        if (uncomp_sz == 0xFFFFFFFFU && o + 8 <= ep + hsz) { uncomp_sz = rd_u64(buf.data() + o); o += 8; }
                        if (comp_sz == 0xFFFFFFFFU && o + 8 <= ep + hsz) { comp_sz = rd_u64(buf.data() + o); o += 8; }
                    }
                    ep += hsz;
                }
            }
            if (data_off + comp_sz > buf.size()) return false;
            const uint8_t* raw_ptr = buf.data() + data_off;
            size_t raw_sz = static_cast<size_t>(comp_sz);
            if (method == 8) {
                if (!inflate_raw(raw_ptr, raw_sz, inflated, static_cast<size_t>(uncomp_sz))) return false;
                raw_ptr = inflated.data(); raw_sz = inflated.size();
            }
            const uint8_t* payload = nullptr;
            size_t payload_sz = 0;
            if (!parse_npy_header(raw_ptr, raw_sz, payload, payload_sz)) return false;

            auto copy_exact = [&](void* dst, size_t bytes, int bit) -> bool {
                if (payload_sz != bytes) return false;
                std::memcpy(dst, payload, bytes); mark(bit); return true;
            };
            auto copy_vec_i8 = [&](std::vector<int8_t>& v, size_t n, int bit) -> bool {
                if (payload_sz != n) return false;
                v.resize(n); std::memcpy(v.data(), payload, n); mark(bit); return true;
            };
            auto copy_vec_i16 = [&](std::vector<int16_t>& v, size_t n, int bit) -> bool {
                if (payload_sz != n * 2) return false;
                v.resize(n); std::memcpy(v.data(), payload, n * 2); mark(bit); return true;
            };

            if      (name == "W_lin.npy")          { if (!copy_exact(W_lin, sizeof(W_lin), 0)) return false; }
            else if (name == "b_lin.npy")          { if (!copy_exact(b_lin, sizeof(b_lin), 1)) return false; }
            else if (name == "W1_ray.npy")         { if (!copy_vec_i8(W1_ray_raw, IN_DIM * N_RAY, 2)) return false; }
            else if (name == "b1_ray.npy")         { if (!copy_exact(b1_ray, sizeof(b1_ray), 3)) return false; }
            else if (name == "W1_psq.npy")         { if (!copy_vec_i8(W1_psq_raw, IN_DIM * PSQ_DIM, 4)) return false; }
            else if (name == "b1_psq.npy")         { if (!copy_exact(b1_psq, sizeof(b1_psq), 5)) return false; }
            else if (name == "W1_pstruct.npy")     { if (!copy_vec_i16(W1_pstruct_raw, IN_DIM * H_PSTRUCT, 6)) return false; }
            else if (name == "b1_pstruct.npy")     { if (!copy_exact(b1_pstruct, sizeof(b1_pstruct), 7)) return false; }
            else if (name == "W_pstruct_out.npy")  { if (!copy_exact(W_pstruct_out, sizeof(W_pstruct_out), 8)) return false; }
            else if (name == "W1_k.npy")           { if (!copy_vec_i16(W1_k_raw, K_BUCKETS * IN_DIM * H_K, 9)) return false; }
            else if (name == "b1_k.npy")           { if (!copy_exact(b1_k, sizeof(b1_k), 10)) return false; }
            else if (name == "W_k_out.npy")        { if (!copy_exact(W_k_out, sizeof(W_k_out), 11)) return false; }
            else if (name == "l2_ptr.npy")         { if (!copy_exact(l2_ptr_raw, sizeof(l2_ptr_raw), 12)) return false; }
            else if (name == "l2_dst.npy")         { l2_dst_raw.assign(payload, payload + payload_sz); mark(13); }
            else if (name == "l2_plane.npy")       { l2_plane_raw.assign(payload, payload + payload_sz); mark(14); }
            else if (name == "l2_ray.npy")         {
                if (payload_sz & 1) return false;
                l2_ray_raw.resize(payload_sz / 2); std::memcpy(l2_ray_raw.data(), payload, payload_sz); mark(15);
            }
            else if (name == "l2_mflag.npy")       { l2_mflag_raw.assign(payload, payload + payload_sz); mark(16); }
            else if (name == "l2_cnt_group.npy")   { if (!copy_exact(l2_cnt_group, sizeof(l2_cnt_group), 17)) return false; }
            else if (name == "l2_mob_slot.npy")    { if (!copy_exact(l2_mob_slot, sizeof(l2_mob_slot), 18)) return false; }
            else if (name == "l2_mob_safe_ch.npy") { if (!copy_exact(l2_mob_safe_ch, sizeof(l2_mob_safe_ch), 19)) return false; }
            else if (name == "W_mob_1.npy")        { if (!copy_exact(W_mob_1, sizeof(W_mob_1), 20)) return false; }
            else if (name == "b_mob_1.npy")        { if (!copy_exact(b_mob_1, sizeof(b_mob_1), 21)) return false; }
            else if (name == "W_mob_mg.npy")       { if (!copy_exact(W_mob_mg, sizeof(W_mob_mg), 22)) return false; }
            else if (name == "b_mob_mg.npy")       { if (!copy_exact(b_mob_mg, sizeof(b_mob_mg), 23)) return false; }
            else if (name == "W_mob_eg.npy")       { if (!copy_exact(W_mob_eg, sizeof(W_mob_eg), 24)) return false; }
            else if (name == "b_mob_eg.npy")       { if (!copy_exact(b_mob_eg, sizeof(b_mob_eg), 25)) return false; }
            else if (name == "Z_const.npy")        { if (!copy_exact(Z_const_raw, sizeof(Z_const_raw), 26)) return false; }
            else if (name == "W_safe.npy")         { if (!copy_exact(W_safe_raw, sizeof(W_safe_raw), 27)) return false; }
            else if (name == "b_safe.npy")         { if (!copy_exact(b_safe_raw, sizeof(b_safe_raw), 28)) return false; }
            else if (name == "W3a.npy")            { if (!copy_exact(W3a_raw, sizeof(W3a_raw), 29)) return false; }
            else if (name == "b3a.npy")            { if (!copy_exact(b3a_raw, sizeof(b3a_raw), 30)) return false; }
            else if (name == "W3b.npy")            { if (!copy_exact(W3b_raw, sizeof(W3b_raw), 31)) return false; }
            else if (name == "b3b.npy")            { if (!copy_exact(b3b_raw, sizeof(b3b_raw), 32)) return false; }
            else if (name == "W_out_lin.npy")      { if (!copy_exact(W_out_lin_raw, sizeof(W_out_lin_raw), 33)) return false; }
            else if (name == "b_out_lin.npy")      { if (!copy_exact(b_out_lin, sizeof(b_out_lin), 34)) return false; }
            else if (name == "W4a.npy")            { if (!copy_exact(W4a_raw, sizeof(W4a_raw), 35)) return false; }
            else if (name == "b4a.npy")            { if (!copy_exact(b4a_raw, sizeof(b4a_raw), 36)) return false; }
            else if (name == "W4b.npy")            { if (!copy_exact(W4b_raw, sizeof(W4b_raw), 37)) return false; }
            else if (name == "b4b.npy")            { if (!copy_exact(b4b_raw, sizeof(b4b_raw), 38)) return false; }
            else if (name == "W4_out.npy")         { if (!copy_exact(W4_out_raw, sizeof(W4_out_raw), 39)) return false; }
            else if (name == "b4_out.npy")         { if (!copy_exact(b4_out, sizeof(b4_out), 40)) return false; }

            pos = data_off + static_cast<size_t>(comp_sz);
        }
        if (got_mask != ((1ULL << 41) - 1ULL)) return false;

        // 1. Algebraic check of W1_ray occupancy uniformity
        ray_occ_uniform = true;
        for (int sq = 0; sq < 64 && ray_occ_uniform; ++sq) {
            const int8_t* base = &W1_ray_raw[sq * N_RAY];
            for (int p = 1; p < 12; ++p) {
                if (std::memcmp(base, &W1_ray_raw[(p * 64 + sq) * N_RAY], N_RAY) != 0) {
                    ray_occ_uniform = false; break;
                }
            }
        }
        if (ray_occ_uniform) {
            sq_ray_ptr.assign(65, 0); sq_ray_nz.clear();
            for (int sq = 0; sq < 64; ++sq) {
                sq_ray_ptr[sq] = static_cast<int>(sq_ray_nz.size());
                const int8_t* row = &W1_ray_raw[sq * N_RAY];
                for (int r = 0; r < N_RAY; ++r)
                    if (row[r] != 0) sq_ray_nz.push_back({static_cast<uint16_t>(r), row[r], 0});
            }
            sq_ray_ptr[64] = static_cast<int>(sq_ray_nz.size());
        } else {
            feat_ray_ptr.assign(IN_DIM + 1, 0); feat_ray_nz.clear();
            for (int f_i = 0; f_i < IN_DIM; ++f_i) {
                feat_ray_ptr[f_i] = static_cast<int>(feat_ray_nz.size());
                const int8_t* row = &W1_ray_raw[f_i * N_RAY];
                for (int r = 0; r < N_RAY; ++r)
                    if (row[r] != 0) feat_ray_nz.push_back({static_cast<uint16_t>(r), row[r], 0});
            }
            feat_ray_ptr[IN_DIM] = static_cast<int>(feat_ray_nz.size());
        }

        // 2. Algebraic check of pawn-only invariance for W1_psq and W1_pstruct
        pawn_only_valid = true;
        for (int p = 0; p < 12 && pawn_only_valid; ++p) {
            if (p == 0 || p == 6) continue;
            for (int sq = 0; sq < 64; ++sq) {
                int f_i = p * 64 + sq;
                const int8_t* r1 = &W1_psq_raw[f_i * PSQ_DIM];
                for (int j = 0; j < PSQ_DIM; ++j) if (r1[j] != 0) { pawn_only_valid = false; break; }
                const int16_t* r2 = &W1_pstruct_raw[f_i * H_PSTRUCT];
                for (int j = 0; j < H_PSTRUCT; ++j) if (r2[j] != 0) { pawn_only_valid = false; break; }
            }
        }
        if (!pawn_only_valid) return false;

        psq_col_ptr.assign(129, 0); psq_nz.clear();
        pstruct_col_ptr.assign(129, 0); pstruct_nz.clear();
        for (int pi = 0; pi < 128; ++pi) {
            int f_i = (pi < 64) ? pi : (6 * 64 + (pi - 64));
            psq_col_ptr[pi] = static_cast<int>(psq_nz.size());
            const int8_t* r1 = &W1_psq_raw[f_i * PSQ_DIM];
            for (int j = 0; j < PSQ_DIM; ++j)
                if (r1[j] != 0) psq_nz.push_back({static_cast<uint16_t>(j), r1[j], 0});
            pstruct_col_ptr[pi] = static_cast<int>(pstruct_nz.size());
            const int16_t* r2 = &W1_pstruct_raw[f_i * H_PSTRUCT];
            for (int j = 0; j < H_PSTRUCT; ++j)
                if (r2[j] != 0) pstruct_nz.push_back({static_cast<uint16_t>(j), r2[j]});
        }
        psq_col_ptr[128] = static_cast<int>(psq_nz.size());
        pstruct_col_ptr[128] = static_cast<int>(pstruct_nz.size());

        pstruct_extra_ptr.assign(H_PSTRUCT + 1, 0); pstruct_extra_nz.clear();
        for (int j = 0; j < H_PSTRUCT; ++j) {
            pstruct_w0[j] = W_pstruct_out[j][0];
            pstruct_w1[j] = W_pstruct_out[j][1];
            pstruct_extra_ptr[j] = static_cast<int>(pstruct_extra_nz.size());
            for (int c = 2; c < PSTRUCT_OUT; ++c)
                if (W_pstruct_out[j][c] != 0) pstruct_extra_nz.push_back({static_cast<uint16_t>(c), W_pstruct_out[j][c]});
        }
        pstruct_extra_ptr[H_PSTRUCT] = static_cast<int>(pstruct_extra_nz.size());
        pstruct_extra_flat.clear();
        for (int j = 0; j < H_PSTRUCT; ++j)
            for (int k = pstruct_extra_ptr[j]; k < pstruct_extra_ptr[j + 1]; ++k)
                pstruct_extra_flat.push_back({static_cast<uint16_t>(j), static_cast<uint8_t>(pstruct_extra_nz[k].row), 0, pstruct_extra_nz[k].val});

        // 3. Compact sparse HalfKAv2_hm table wk_nz
        wk_col_ptr.assign(K_BUCKETS * IN_DIM + 1, 0); wk_nz.clear();
        for (int kb = 0; kb < K_BUCKETS; ++kb) {
            for (int f_i = 0; f_i < IN_DIM; ++f_i) {
                int idx = kb * IN_DIM + f_i;
                wk_col_ptr[idx] = static_cast<int>(wk_nz.size());
                const int16_t* row = &W1_k_raw[idx * H_K];
                for (int r = 0; r < H_K; ++r)
                    if (row[r] != 0) wk_nz.push_back({static_cast<uint16_t>(r), row[r]});
            }
        }
        wk_col_ptr[K_BUCKETS * IN_DIM] = static_cast<int>(wk_nz.size());
        for (int i = 0; i < H_K; ++i) {
            W_k_out_mg[i] = W_k_out[i][0];
            W_k_out_eg[i] = W_k_out[i][1];
            W_k_out_un[i] = W_k_out[i][2];
        }

        // 4. Algebraic grouping of Layer-2 bilinear edges + Disjoint-Ray LUT compilation
        const size_t n_edges = static_cast<size_t>(l2_ptr_raw[IN_DIM]);
        if (l2_dst_raw.size() != n_edges || l2_plane_raw.size() != n_edges ||
            l2_ray_raw.size() != n_edges || l2_mflag_raw.size() != n_edges) return false;

        bool ray_mask_ok = ray_occ_uniform;
        std::memset(ray_masks, 0, sizeof(ray_masks));
        for (int r = 0; r < N_RAY && ray_mask_ok; ++r)
            if (b1_ray[r] != 1) ray_mask_ok = false;
        for (int sq = 0; sq < 64 && ray_mask_ok; ++sq) {
            const int8_t* row = &W1_ray_raw[static_cast<size_t>(sq) * N_RAY];
            for (int r = 0; r < N_RAY; ++r) {
                if (row[r] == -1) ray_masks[r] |= (1ULL << sq);
                else if (row[r] != 0) { ray_mask_ok = false; break; }
            }
        }

        l2_runs.clear();
        l2_ray_edges.clear();
        l2_lut_groups.clear();
        l2_lut_data.clear();
        for (int p = 0; p < 12; ++p) l2_piece_active[p] = false;

        std::map<uint64_t, std::pair<uint64_t, uint8_t>> mask_magic_cache;
        std::map<std::pair<uint64_t, std::vector<uint64_t>>, uint32_t> lut_dedup;
        ray_lut_valid = ray_mask_ok;

        auto get_magic = [&](uint64_t m, uint64_t& mult, uint8_t& sh) -> bool {
            auto it = mask_magic_cache.find(m);
            if (it != mask_magic_cache.end()) { mult = it->second.first; sh = it->second.second; return true; }
            if (!find_mask_magic(m, mult, sh)) return false;
            mask_magic_cache[m] = {mult, sh};
            return true;
        };

        for (int f_i = 0; f_i < IN_DIM; ++f_i) {
            l2_run_ptr[f_i] = static_cast<int32_t>(l2_runs.size());
            int st = l2_ptr_raw[f_i], en = l2_ptr_raw[f_i + 1];
            if (st == en) continue;
            l2_piece_active[f_i / 64] = true;

            struct TmpGrp { uint64_t cmask = 0; std::vector<L2RayEdge> redges; bool used = false; uint8_t pl = 0, mf = 0, grp = 0; };
            TmpGrp grps[C_L2_PLANES * 2];
            for (int e = st; e < en; ++e) {
                uint8_t pl = l2_plane_raw[e];
                uint8_t mf = l2_mflag_raw[e] ? 1 : 0;
                uint8_t grp = (l2_cnt_group[pl] == 0) ? 1 : ((l2_cnt_group[pl] == 1) ? 2 : 0);
                int gi = pl * 2 + mf;
                grps[gi].used = true;
                grps[gi].pl = pl; grps[gi].mf = mf; grps[gi].grp = grp;
                uint16_t r_id = l2_ray_raw[e];
                uint8_t dst = l2_dst_raw[e];
                if (r_id == 0) grps[gi].cmask |= (1ULL << dst);
                else grps[gi].redges.push_back({static_cast<uint16_t>(r_id - 1), dst, 0});
            }
            for (int gi = 0; gi < C_L2_PLANES * 2; ++gi) {
                if (!grps[gi].used) continue;
                int32_t rst = static_cast<int32_t>(l2_ray_edges.size());
                for (const auto& re : grps[gi].redges) l2_ray_edges.push_back(re);
                int32_t ren = static_cast<int32_t>(l2_ray_edges.size());
                int32_t lst = static_cast<int32_t>(l2_lut_groups.size());

                if (ray_lut_valid && !grps[gi].redges.empty()) {
                    struct Comp { uint64_t mask; std::vector<std::pair<uint64_t, uint8_t>> edges; };
                    std::vector<Comp> comps;
                    for (const auto& re : grps[gi].redges) {
                        uint64_t rm = ray_masks[re.ray];
                        int first_hit = -1;
                        for (int ci = 0; ci < static_cast<int>(comps.size()); ++ci) {
                            if (comps[ci].mask & rm) {
                                if (first_hit < 0) {
                                    first_hit = ci;
                                    comps[ci].mask |= rm;
                                    comps[ci].edges.push_back({rm, re.dst});
                                } else {
                                    comps[first_hit].mask |= comps[ci].mask;
                                    comps[first_hit].edges.insert(comps[first_hit].edges.end(),
                                                                  comps[ci].edges.begin(), comps[ci].edges.end());
                                    comps.erase(comps.begin() + ci);
                                    --ci;
                                }
                            }
                        }
                        if (first_hit < 0) comps.push_back({rm, {{rm, re.dst}}});
                    }
                    std::vector<Comp> merged;
                    for (auto& c : comps) {
                        if (p_popcnt(c.mask) > 6) { ray_lut_valid = false; break; }
                        bool placed = false;
                        for (auto& mg : merged) {
                            uint64_t um = mg.mask | c.mask;
                            if (p_popcnt(um) <= 6) {
                                uint64_t tm = 0; uint8_t ts = 0;
                                if (get_magic(um, tm, ts)) {
                                    mg.mask = um;
                                    mg.edges.insert(mg.edges.end(), c.edges.begin(), c.edges.end());
                                    placed = true;
                                    break;
                                }
                            }
                        }
                        if (!placed) merged.push_back(std::move(c));
                    }
                    if (ray_lut_valid) {
                        for (const auto& mg : merged) {
                            uint64_t mult = 0; uint8_t sh = 0;
                            if (!get_magic(mg.mask, mult, sh)) { ray_lut_valid = false; break; }
                            const uint32_t tbl_sz = 1U << (64 - sh);
                            std::vector<uint64_t> tbl(tbl_sz, 0ULL);
                            uint64_t sub = 0;
                            const int n_sub = 1 << p_popcnt(mg.mask);
                            for (int si = 0; si < n_sub; ++si) {
                                uint64_t out_m = 0ULL;
                                for (const auto& ed : mg.edges)
                                    if ((sub & ed.first) == 0ULL) out_m |= (1ULL << ed.second);
                                tbl[static_cast<uint32_t>((sub * mult) >> sh)] = out_m;
                                sub = (sub - mg.mask) & mg.mask;
                            }
                            auto key = std::make_pair(mg.mask, tbl);
                            auto dit = lut_dedup.find(key);
                            uint32_t off = (dit != lut_dedup.end()) ? dit->second : static_cast<uint32_t>(l2_lut_data.size());
                            if (dit == lut_dedup.end()) {
                                l2_lut_data.insert(l2_lut_data.end(), tbl.begin(), tbl.end());
                                lut_dedup.emplace(std::move(key), off);
                            }
                            l2_lut_groups.push_back({mg.mask, mult, off, sh, {0, 0, 0}});
                        }
                    }
                }
                int32_t len = static_cast<int32_t>(l2_lut_groups.size());
                l2_runs.push_back({grps[gi].cmask, rst, ren, lst, len, grps[gi].pl, grps[gi].grp, grps[gi].mf, 0});
            }
        }
        l2_run_ptr[IN_DIM] = static_cast<int32_t>(l2_runs.size());

        for (int sl = 0; sl < 8; ++sl) {
            for (int mc = 0; mc <= 64; ++mc) {
                float mf = static_cast<float>(mc);
                float dmg = b_mob_mg[sl], deg = b_mob_eg[sl];
                for (int k = 0; k < 3; ++k) {
                    float h = W_mob_1[sl][k] * mf + b_mob_1[sl][k];
                    if (h < 0.0f) h = 0.0f; else if (h > 1.0f) h = 1.0f;
                    dmg += W_mob_mg[sl][k] * h;
                    deg += W_mob_eg[sl][k] * h;
                }
                mob_lut_mg[sl][mc] = dmg;
                mob_lut_eg[sl][mc] = deg;
            }
        }

        // 5. Compile Layer 3 static masks & fixed-width branchless bit-parallel 1x1 Conv tables
        constexpr uint8_t ALL1_CH = C_Z_TOTAL;     // 76 -> ~0ULL
        constexpr uint8_t ALL0_CH = C_Z_TOTAL + 1; // 77 -> 0ULL
        for (int c = 0; c < 5; ++c) {
            uint64_t mask = 0ULL;
            for (int sq = 0; sq < 64; ++sq) if (Z_const_raw[c][sq]) mask |= (1ULL << sq);
            Z_const_bits[c] = mask;
        }
        for (int r = 0; r < 2; ++r) safe_rows[r] = compile_conv1x1(W_safe_raw[r], 28, b_safe_raw[r]);
        for (int r = 0; r < C_Z_DERIVED; ++r) {
            w3a_rows[r] = compile_conv1x1(W3a_raw[r], C_Z_BASE, b3a_raw[r]);
            if (w3a_rows[r].mode == 1 && w3a_rows[r].n_pos <= 6) {
                w3a_row_fast_or6[r] = true;
                uint8_t ch[6] = {ALL0_CH, ALL0_CH, ALL0_CH, ALL0_CH, ALL0_CH, ALL0_CH};
                for (int i = 0; i < w3a_rows[r].n_pos; ++i) ch[i] = w3a_rows[r].pos_ch[i];
                w3a_fast_or6[r] = {ch[0], ch[1], ch[2], ch[3], ch[4], ch[5]};
            } else {
                w3a_row_fast_or6[r] = false;
            }
        }
        w3b_all_fast = true;
        for (int r = 0; r < C3_OUT; ++r) {
            w3b_rows[r] = compile_conv1x1(W3b_raw[r], C_Z_TOTAL, b3b_raw[r]);
            if (w3b_rows[r].mode == 2 && w3b_rows[r].n_pos <= 4 && w3b_rows[r].n_neg <= 2) {
                uint8_t pc[4] = {ALL1_CH, ALL1_CH, ALL1_CH, ALL1_CH};
                uint8_t nc[2] = {ALL0_CH, ALL0_CH};
                for (int i = 0; i < w3b_rows[r].n_pos; ++i) pc[i] = w3b_rows[r].pos_ch[i];
                for (int i = 0; i < w3b_rows[r].n_neg; ++i) nc[i] = w3b_rows[r].neg_ch[i];
                w3b_fast[r] = {pc[0], pc[1], pc[2], pc[3], nc[0], nc[1]};
            } else {
                w3b_all_fast = false;
            }
        }

        // 6. Paired sparse Layer 4 linear skip (fused with W3b) + algebraically deduplicated GLU
        out_lin_nz.clear();
        for (int r = 0; r < C3_OUT; ++r) {
            w3b_lin_w0[r] = W_out_lin_raw[0][60 + r];
            w3b_lin_w1[r] = W_out_lin_raw[1][60 + r];
        }
        for (int c = 0; c < U_DIM; ++c) {
            if (c >= 60 && c < 60 + C3_OUT) continue; // fused directly into W3b loop!
            if (W_out_lin_raw[0][c] != 0.0f || W_out_lin_raw[1][c] != 0.0f) {
                out_lin_nz.push_back({static_cast<uint16_t>(c), 0, W_out_lin_raw[0][c], W_out_lin_raw[1][c]});
            }
        }
        bool u_used_by_w4[U_DIM]{};
        for (int j = 0; j < H4_DIM; ++j) {
            if (W4_out_raw[0][j] == 0.0f && W4_out_raw[1][j] == 0.0f && W4_out_raw[2][j] == 0.0f) continue;
            for (int c = 0; c < U_DIM; ++c)
                if (W4a_raw[j][c] != 0.0f || W4b_raw[j][c] != 0.0f) u_used_by_w4[c] = true;
        }
        w3b_int_fast = w3b_all_fast;
        for (int r = 0; r < C3_OUT && w3b_int_fast; ++r) {
            float w0 = w3b_lin_w0[r], w1 = w3b_lin_w1[r];
            if (std::floor(w0) != w0 || std::floor(w1) != w1 || std::fabs(w0) > 10000.0f || std::fabs(w1) > 10000.0f)
                w3b_int_fast = false;
        }
        w3b_u_list.clear();
        w3b_lin_list.clear();
        w3b_lin_20.clear();
        w3b_lin_21.clear();
        if (w3b_int_fast) {
            for (int r = 0; r < C3_OUT; ++r) {
                const FastAndNot& fn = w3b_fast[r];
                int16_t iw0 = static_cast<int16_t>(std::lround(w3b_lin_w0[r]));
                int16_t iw1 = static_cast<int16_t>(std::lround(w3b_lin_w1[r]));
                if (u_used_by_w4[60 + r]) {
                    w3b_u_list.push_back({fn.p0, fn.p1, fn.p2, fn.p3, fn.n0, fn.n1, static_cast<uint8_t>(r), 0, iw0, iw1});
                } else if (iw0 != 0 || iw1 != 0) {
                    if (w3b_rows[r].n_pos == 2 && w3b_rows[r].n_neg == 0) {
                        w3b_lin_20.push_back({fn.p0, fn.p1, iw0, iw1});
                    } else if (w3b_rows[r].n_pos == 2 && w3b_rows[r].n_neg == 1) {
                        w3b_lin_21.push_back({fn.p0, fn.p1, fn.n0, 0, iw0, iw1});
                    } else {
                        w3b_lin_list.push_back({fn.p0, fn.p1, fn.p2, fn.p3, fn.n0, fn.n1, iw0, iw1});
                    }
                }
            }
        }

        h4_const2.clear();
        h4_fast22.clear();
        w4a_nz.clear(); w4b_nz.clear();
        active_h4_cnt = 0;
        int orig_idx[H4_DIM]{};
        for (int j = 0; j < H4_DIM; ++j) {
            if (W4_out_raw[0][j] == 0.0f && W4_out_raw[1][j] == 0.0f && W4_out_raw[2][j] == 0.0f) continue;

            int na = 0, nb = 0;
            uint16_t ca[2] = {static_cast<uint16_t>(U_DIM), static_cast<uint16_t>(U_DIM)};
            float wa[2] = {0.0f, 0.0f};
            uint16_t cb[2] = {static_cast<uint16_t>(U_DIM), static_cast<uint16_t>(U_DIM)};
            float wb[2] = {0.0f, 0.0f};
            for (int c = 0; c < U_DIM; ++c) {
                if (W4a_raw[j][c] != 0.0f) { if (na < 2) { ca[na] = static_cast<uint16_t>(c); wa[na] = W4a_raw[j][c]; } ++na; }
                if (W4b_raw[j][c] != 0.0f) { if (nb < 2) { cb[nb] = static_cast<uint16_t>(c); wb[nb] = W4b_raw[j][c]; } ++nb; }
            }
            if (nb == 0 && na <= 2) {
                float cbv = b4b_raw[j];
                cbv = cbv < 0.0f ? 0.0f : (cbv > 1.0f ? 1.0f : cbv);
                if (cbv > 0.0f) {
                    h4_const2.push_back({b4a_raw[j], wa[0], wa[1],
                                         W4_out_raw[0][j] * cbv, W4_out_raw[1][j] * cbv, W4_out_raw[2][j] * cbv,
                                         ca[0], ca[1]});
                }
                continue;
            }
            if (na <= 2 && nb <= 2) {
                h4_fast22.push_back({b4a_raw[j], wa[0], wa[1], b4b_raw[j], wb[0], wb[1],
                                     W4_out_raw[0][j], W4_out_raw[1][j], W4_out_raw[2][j],
                                     ca[0], ca[1], cb[0], cb[1]});
                continue;
            }

            int aj = active_h4_cnt++;
            orig_idx[aj] = j;
            b4a[aj] = b4a_raw[j];
            b4b[aj] = b4b_raw[j];
            W4_out[0][aj] = W4_out_raw[0][j];
            W4_out[1][aj] = W4_out_raw[1][j];
            W4_out[2][aj] = W4_out_raw[2][j];

            int src_a = -1;
            for (int p = 0; p < aj; ++p) {
                if (std::memcmp(W4a_raw[j], W4a_raw[orig_idx[p]], sizeof(W4a_raw[j])) == 0) { src_a = p; break; }
            }
            h4_dot_src_a[aj] = static_cast<int8_t>(src_a);

            if (nb == 0) {
                h4_b_mode[aj] = 2;
                float cbv = b4b_raw[j];
                h4_const_b[aj] = cbv < 0.0f ? 0.0f : (cbv > 1.0f ? 1.0f : cbv);
            } else if (b4a_raw[j] == b4b_raw[j] &&
                       std::memcmp(W4a_raw[j], W4b_raw[j], sizeof(W4a_raw[j])) == 0) {
                h4_b_mode[aj] = 1;
                h4_const_b[aj] = 0.0f;
            } else {
                h4_b_mode[aj] = 0;
                h4_const_b[aj] = 0.0f;
            }

            w4a_ptr[aj] = static_cast<int>(w4a_nz.size());
            w4b_ptr[aj] = static_cast<int>(w4b_nz.size());
            if (src_a < 0)
                for (int c = 0; c < U_DIM; ++c)
                    if (W4a_raw[j][c] != 0.0f) w4a_nz.push_back({static_cast<uint16_t>(c), 0, W4a_raw[j][c]});
            if (h4_b_mode[aj] == 0)
                for (int c = 0; c < U_DIM; ++c)
                    if (W4b_raw[j][c] != 0.0f) w4b_nz.push_back({static_cast<uint16_t>(c), 0, W4b_raw[j][c]});
        }
        w4a_ptr[active_h4_cnt] = static_cast<int>(w4a_nz.size());
        w4b_ptr[active_h4_cnt] = static_cast<int>(w4b_nz.size());

        for (int pt = 0; pt < 5; ++pt) {
            int64_t sum = 0;
            for (int sq = 0; sq < 64; ++sq) sum += W_lin[pt * 64 + sq][0];
            see_val[pt] = std::max(50, static_cast<int>(sum / (64 * QA_LIN)));
        }
        see_val[5] = 20000;

        loaded = true;
        return true;
    }

    struct PawnBlockEntry {
        uint64_t wp = ~0ULL;
        uint64_t bp = ~0ULL;
        uint64_t psq_bits[C_PSQ]{};
        int32_t pstruct_out[PSTRUCT_OUT]{};
    };

    inline void compute_pawn_block(uint64_t wp, uint64_t bp, PawnBlockEntry& pe) const {
        int8_t pacc_sq[PSQ_DIM];
        int16_t pacc_st[H_PSTRUCT];
        std::memcpy(pacc_sq, b1_psq, sizeof(pacc_sq));
        std::memcpy(pacc_st, b1_pstruct, sizeof(pacc_st));

        const SparseI8* __restrict snz = psq_nz.data();
        const SparseI16* __restrict tnz = pstruct_nz.data();
        uint64_t b = wp;
        while (b) {
            int sq = p_lsb(b);
            for (int k = psq_col_ptr[sq], en = psq_col_ptr[sq + 1]; k < en; ++k)
                pacc_sq[snz[k].row] += snz[k].val;
            for (int k = pstruct_col_ptr[sq], en = pstruct_col_ptr[sq + 1]; k < en; ++k)
                pacc_st[tnz[k].row] += tnz[k].val;
        }
        b = bp;
        while (b) {
            int pi = p_lsb(b) + 64;
            for (int k = psq_col_ptr[pi], en = psq_col_ptr[pi + 1]; k < en; ++k)
                pacc_sq[snz[k].row] += snz[k].val;
            for (int k = pstruct_col_ptr[pi], en = pstruct_col_ptr[pi + 1]; k < en; ++k)
                pacc_st[tnz[k].row] += tnz[k].val;
        }

        for (int ch = 0; ch < C_PSQ; ++ch) {
            uint64_t mask = 0ULL;
            const int8_t* p = &pacc_sq[ch * 64];
            for (int sq = 0; sq < 64; ++sq) {
                mask |= (static_cast<uint64_t>(p[sq] > 0) << sq);
            }
            pe.psq_bits[ch] = mask;
        }

        alignas(32) int16_t clamped[H_PSTRUCT];
        int32_t out0 = 0, out1 = 0;
        for (int j = 0; j < H_PSTRUCT; ++j) {
            int16_t v = pacc_st[j];
            v = v < 0 ? 0 : (v > QA_PAWN ? QA_PAWN : v);
            clamped[j] = v;
            out0 += static_cast<int32_t>(v) * pstruct_w0[j];
            out1 += static_cast<int32_t>(v) * pstruct_w1[j];
        }
        int32_t out[PSTRUCT_OUT]{};
        out[0] = out0;
        out[1] = out1;
        for (const auto& ex : pstruct_extra_flat) {
            out[ex.row] += static_cast<int32_t>(clamped[ex.j]) * ex.val;
        }
        std::memcpy(pe.pstruct_out, out, sizeof(out));
        pe.wp = wp;
        pe.bp = bp;
    }

    inline int forward(const uint64_t bb[12],
                       const int32_t acc_lin[LIN_DIM],
                       const int8_t acc_ray[N_RAY],
                       const PawnBlockEntry& pe,
                       const int16_t acc_wk[H_K],
                       const int16_t acc_bk[H_K],
                       int stm, int castling, int halfmove) const {
        uint64_t Z[C_Z_ALL];
        for (int p = 0; p < 12; ++p) Z[p] = bb[p];
        for (int c = 0; c < C_PSQ; ++c) Z[12 + c] = pe.psq_bits[c];
        Z[C_Z_TOTAL] = ~0ULL;
        Z[C_Z_TOTAL + 1] = 0ULL;

        const uint64_t safe_bits[2] = {
            eval_conv1x1(safe_rows[0], Z),
            eval_conv1x1(safe_rows[1], Z)
        };

        // Layer 2: Grouped Branchless Sparse Bilinear Ray-Attention + Concave Mobility
        uint64_t h2_sq[C_L2_PLANES]{};
        uint64_t w_any = pe.psq_bits[0];
        uint64_t w_by2 = pe.psq_bits[2];
        uint64_t b_any = pe.psq_bits[1];
        uint64_t b_by2 = pe.psq_bits[3];
        float mob_mg = 0.0f;
        float mob_eg = 0.0f;

        const L2Run* __restrict runs = l2_runs.data();
        if (__builtin_expect(ray_lut_valid, 1)) {
            const uint64_t occ_all = bb[0] | bb[1] | bb[2] | bb[3] | bb[4] | bb[5] |
                                     bb[6] | bb[7] | bb[8] | bb[9] | bb[10] | bb[11];
            const L2LutGroup* __restrict lgs = l2_lut_groups.data();
            const uint64_t* __restrict ldata = l2_lut_data.data();
            for (int p = 0; p < 12; ++p) {
                if (!l2_piece_active[p]) continue;
                uint64_t b = bb[p];
                while (b) {
                    int sq = p_lsb(b);
                    int f = p * 64 + sq;
                    int8_t sl = l2_mob_slot[f];
                    uint64_t piece_mob = 0ULL;
                    for (int ri = l2_run_ptr[f], ren = l2_run_ptr[f + 1]; ri < ren; ++ri) {
                        const L2Run& run = runs[ri];
                        uint64_t m = run.const_mask;
                        for (int g = run.lut_st, gen = run.lut_en; g < gen; ++g) {
                            const L2LutGroup& lg = lgs[g];
                            m |= ldata[lg.lut_off + static_cast<uint32_t>(((occ_all & lg.mask) * lg.mult) >> lg.shift)];
                        }
                        h2_sq[run.pl] |= m;
                        if (run.grp == 1) { w_by2 |= (w_any & m); w_any |= m; }
                        else if (run.grp == 2) { b_by2 |= (b_any & m); b_any |= m; }
                        if (run.mflag) piece_mob |= m;
                    }
                    if (sl >= 0) {
                        int mc = p_popcnt(piece_mob & safe_bits[l2_mob_safe_ch[sl]]);
                        mob_mg += mob_lut_mg[sl][mc];
                        mob_eg += mob_lut_eg[sl][mc];
                    }
                }
            }
        } else {
            const L2RayEdge* __restrict redges = l2_ray_edges.data();
            for (int p = 0; p < 12; ++p) {
                if (!l2_piece_active[p]) continue;
                uint64_t b = bb[p];
                while (b) {
                    int sq = p_lsb(b);
                    int f = p * 64 + sq;
                    int8_t sl = l2_mob_slot[f];
                    uint64_t piece_mob = 0ULL;
                    for (int ri = l2_run_ptr[f], ren = l2_run_ptr[f + 1]; ri < ren; ++ri) {
                        const L2Run& run = runs[ri];
                        uint64_t m = run.const_mask;
                        for (int e = run.ray_st, een = run.ray_en; e < een; ++e) {
                            m |= (static_cast<uint64_t>(acc_ray[redges[e].ray] > 0) << redges[e].dst);
                        }
                        h2_sq[run.pl] |= m;
                        if (run.grp == 1) { w_by2 |= (w_any & m); w_any |= m; }
                        else if (run.grp == 2) { b_by2 |= (b_any & m); b_any |= m; }
                        if (run.mflag) piece_mob |= m;
                    }
                    if (sl >= 0) {
                        int mc = p_popcnt(piece_mob & safe_bits[l2_mob_safe_ch[sl]]);
                        mob_mg += mob_lut_mg[sl][mc];
                        mob_eg += mob_lut_eg[sl][mc];
                    }
                }
            }
        }

        for (int c = 0; c < C_L2_PLANES; ++c) Z[28 + c] = h2_sq[c];
        Z[46] = w_any;
        Z[47] = w_by2;
        Z[48] = b_any;
        Z[49] = b_by2;
        Z[50] = Z_const_bits[0];
        Z[51] = Z_const_bits[1];
        Z[52] = Z_const_bits[2];
        Z[53] = Z_const_bits[3];
        Z[54] = Z_const_bits[4];

        // Layer 3A: Derived spatial planes (fixed-width branchless OR6 when valid)
        for (int r = 0; r < C_Z_DERIVED; ++r) {
            if (__builtin_expect(w3a_row_fast_or6[r], 1)) {
                const FastOr6& fo = w3a_fast_or6[r];
                Z[C_Z_BASE + r] = Z[fo.c0] | Z[fo.c1] | Z[fo.c2] | Z[fo.c3] | Z[fo.c4] | Z[fo.c5];
            } else {
                Z[C_Z_BASE + r] = eval_conv1x1(w3a_rows[r], Z);
            }
        }

        // Layer 3B + Assemble u[154]
        alignas(32) float u[U_DIM + 1];
        u[U_DIM] = 0.0f;
        constexpr float INV_QL = 1.0f / static_cast<float>(QA_LIN);
        constexpr float INV_QP = 1.0f / static_cast<float>(QA_PAWN);
        constexpr float INV_QK = 1.0f / static_cast<float>(QA_K);

        for (int i = 0; i < LIN_DIM; ++i) u[i] = static_cast<float>(acc_lin[i]) * INV_QL;
        for (int i = 0; i < PSTRUCT_OUT; ++i) u[24 + i] = static_cast<float>(pe.pstruct_out[i]) * INV_QP;

        int32_t kw_mg = 0, kw_eg = 0, kw_un = 0, kb_mg = 0, kb_eg = 0, kb_un = 0;
        for (int i = 0; i < H_K; ++i) {
            int32_t vw = acc_wk[i];
            vw = vw < 0 ? 0 : (vw > QA_K ? QA_K : vw);
            kw_mg += vw * W_k_out_mg[i];
            kw_eg += vw * W_k_out_eg[i];
            kw_un += vw * W_k_out_un[i];
        }
        for (int i = 0; i < H_K; ++i) {
            int32_t vb = acc_bk[i];
            vb = vb < 0 ? 0 : (vb > QA_K ? QA_K : vb);
            kb_mg += vb * W_k_out_mg[i];
            kb_eg += vb * W_k_out_eg[i];
            kb_un += vb * W_k_out_un[i];
        }
        for (int i = 2; i < 14; ++i) {
            int32_t vw = acc_wk[i];
            vw = vw < 0 ? 0 : (vw > QA_K ? QA_K : vw);
            u[34 + (i - 2)] = static_cast<float>(vw) * INV_QK;
            int32_t vb = acc_bk[i];
            vb = vb < 0 ? 0 : (vb > QA_K ? QA_K : vb);
            u[47 + (i - 2)] = static_cast<float>(vb) * INV_QK;
        }
        u[46] = static_cast<float>(kw_un) * INV_QK;
        u[59] = static_cast<float>(kb_un) * INV_QK;

        float mg = b_out_lin[0];
        float eg = b_out_lin[1];
        if (__builtin_expect(w3b_int_fast, 1)) {
            int32_t mg_i0 = 0, eg_i0 = 0, mg_i1 = 0, eg_i1 = 0;
            const FastW3bU* __restrict wu = w3b_u_list.data();
            const int nu = static_cast<int>(w3b_u_list.size());
            for (int i = 0; i < nu; ++i) {
                const FastW3bU& e = wu[i];
                int32_t cnt = p_popcnt(Z[e.p0] & Z[e.p1] & Z[e.p2] & Z[e.p3] & ~Z[e.n0] & ~Z[e.n1]);
                u[60 + e.r] = static_cast<float>(cnt);
                mg_i0 += cnt * e.w0; eg_i0 += cnt * e.w1;
            }
            for (const auto& e : w3b_lin_20) {
                int32_t c = p_popcnt(Z[e.p0] & Z[e.p1]);
                mg_i0 += c * e.w0; eg_i0 += c * e.w1;
            }
            for (const auto& e : w3b_lin_21) {
                int32_t c = p_popcnt(Z[e.p0] & Z[e.p1] & ~Z[e.n0]);
                mg_i1 += c * e.w0; eg_i1 += c * e.w1;
            }
            for (const auto& e : w3b_lin_list) {
                int32_t c = p_popcnt(Z[e.p0] & Z[e.p1] & Z[e.p2] & Z[e.p3] & ~Z[e.n0] & ~Z[e.n1]);
                mg_i0 += c * e.w0; eg_i0 += c * e.w1;
            }
            mg += static_cast<float>(mg_i0 + mg_i1);
            eg += static_cast<float>(eg_i0 + eg_i1);
        } else if (w3b_all_fast) {
            for (int r = 0; r < C3_OUT; ++r) {
                const FastAndNot& fn = w3b_fast[r];
                float cnt = static_cast<float>(p_popcnt(Z[fn.p0] & Z[fn.p1] & Z[fn.p2] & Z[fn.p3] & ~Z[fn.n0] & ~Z[fn.n1]));
                u[60 + r] = cnt;
                mg += w3b_lin_w0[r] * cnt;
                eg += w3b_lin_w1[r] * cnt;
            }
        } else {
            for (int r = 0; r < C3_OUT; ++r) {
                float cnt = static_cast<float>(p_popcnt(eval_conv1x1(w3b_rows[r], Z)));
                u[60 + r] = cnt;
                mg += w3b_lin_w0[r] * cnt;
                eg += w3b_lin_w1[r] * cnt;
            }
        }

        const int hm = halfmove < 0 ? 0 : (halfmove > 100 ? 100 : halfmove);
        u[152] = (stm == 0) ? 1.0f : 0.0f;
        u[153] = (castling & 1) ? 1.0f : 0.0f;
        u[154] = (castling & 2) ? 1.0f : 0.0f;
        u[155] = (castling & 4) ? 1.0f : 0.0f;
        u[156] = (castling & 8) ? 1.0f : 0.0f;
        u[157] = static_cast<float>(hm) * 0.01f;
        u[158] = mob_mg;
        u[159] = mob_eg;
        u[160] = static_cast<float>(kw_mg - kb_mg) * INV_QK;
        u[161] = static_cast<float>(kw_eg - kb_eg) * INV_QK;

        // Layer 4: Remaining sparse linear skip + algebraically deduplicated GLU
        for (const auto& t : out_lin_nz) {
            const float uv = u[t.col];
            mg += t.w0 * uv;
            eg += t.w1 * uv;
        }

        float h4_mg = b4_out[0], h4_eg = b4_out[1], h4_sc = b4_out[2];
        auto clamp01 = [](float x) -> float {
            return x < 0.0f ? 0.0f : (x > 1.0f ? 1.0f : x);
        };
        for (const auto& g : h4_const2) {
            float za = clamp01(g.ba + g.wa0 * u[g.ca0] + g.wa1 * u[g.ca1]);
            h4_mg += g.wmg * za;
            h4_eg += g.weg * za;
            h4_sc += g.wsc * za;
        }
        float h4_mg1 = 0.0f, h4_eg1 = 0.0f, h4_sc1 = 0.0f;
        const H4Fast22* __restrict f22 = h4_fast22.data();
        const int nf22 = static_cast<int>(h4_fast22.size());
        int fi = 0;
        for (; fi + 1 < nf22; fi += 2) {
            const H4Fast22& g0 = f22[fi];
            const H4Fast22& g1 = f22[fi + 1];
            float h0 = clamp01(g0.ba + g0.wa0 * u[g0.ca0] + g0.wa1 * u[g0.ca1]) *
                       clamp01(g0.bb + g0.wb0 * u[g0.cb0] + g0.wb1 * u[g0.cb1]);
            float h1 = clamp01(g1.ba + g1.wa0 * u[g1.ca0] + g1.wa1 * u[g1.ca1]) *
                       clamp01(g1.bb + g1.wb0 * u[g1.cb0] + g1.wb1 * u[g1.cb1]);
            h4_mg  += g0.wmg * h0; h4_eg  += g0.weg * h0; h4_sc  += g0.wsc * h0;
            h4_mg1 += g1.wmg * h1; h4_eg1 += g1.weg * h1; h4_sc1 += g1.wsc * h1;
        }
        if (fi < nf22) {
            const H4Fast22& g0 = f22[fi];
            float h0 = clamp01(g0.ba + g0.wa0 * u[g0.ca0] + g0.wa1 * u[g0.ca1]) *
                       clamp01(g0.bb + g0.wb0 * u[g0.cb0] + g0.wb1 * u[g0.cb1]);
            h4_mg += g0.wmg * h0; h4_eg += g0.weg * h0; h4_sc += g0.wsc * h0;
        }
        h4_mg += h4_mg1; h4_eg += h4_eg1; h4_sc += h4_sc1;

        float raw_dot_a[H4_DIM];
        const SparseF32* __restrict anz = w4a_nz.data();
        const SparseF32* __restrict bnz = w4b_nz.data();
        const int n_h4 = active_h4_cnt;
        for (int j = 0; j < n_h4; ++j) {
            float dota;
            const int8_t s = h4_dot_src_a[j];
            if (s >= 0) {
                dota = raw_dot_a[s];
            } else {
                dota = 0.0f;
                for (int k = w4a_ptr[j], en = w4a_ptr[j + 1]; k < en; ++k) dota += anz[k].val * u[anz[k].col];
            }
            raw_dot_a[j] = dota;
            float za = b4a[j] + dota;
            if (za <= 0.0f) continue;
            if (za > 1.0f) za = 1.0f;
            float zb;
            const uint8_t bm = h4_b_mode[j];
            if (bm == 1) zb = za;
            else if (bm == 2) zb = h4_const_b[j];
            else {
                float dotb = b4b[j];
                for (int k = w4b_ptr[j], en = w4b_ptr[j + 1]; k < en; ++k) dotb += bnz[k].val * u[bnz[k].col];
                if (dotb <= 0.0f) continue;
                zb = dotb > 1.0f ? 1.0f : dotb;
            }
            const float hj = za * zb;
            h4_mg += W4_out[0][j] * hj;
            h4_eg += W4_out[1][j] * hj;
            h4_sc += W4_out[2][j] * hj;
        }
        mg += h4_mg;
        eg += h4_eg;
        float scale = h4_sc < 0.0f ? 0.0f : (h4_sc > 1.0f ? 1.0f : h4_sc);
        float phase = u[2] * (1.0f / 24.0f);
        if (phase < 0.0f) phase = 0.0f; else if (phase > 1.0f) phase = 1.0f;

        int score_w = static_cast<int>(std::floor(static_cast<double>((phase * mg + (1.0f - phase) * eg) * scale) + 0.5));
        return (stm == 0) ? score_w : -score_w;
    }
};

} // namespace chess
