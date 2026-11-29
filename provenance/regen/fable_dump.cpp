// Dumps the network tensors Fable's engine writes at startup (init_net()), without editing
// the author's file: engine.cpp is included verbatim and its main() is renamed by a macro
// so that this file can supply its own. Every value comes from the author's build_units()
// and init_net(); this file only copies arrays out.
// Build: c++ -std=c++17 -pthread -I <entry dir> fable_dump.cpp -o fable_dump
// Run:   ./fable_dump <out dir>
#define main fable_engine_main
#include "engine.cpp"
#undef main
#include "dump_writer.h"

int main(int argc, char** argv) {
    if (argc != 2) { std::fprintf(stderr, "usage: fable_dump <output directory>\n"); return 1; }
    init_tables(); init_zobrist(); init_net();   // the same start-up calls as the engine's main()
    DumpWriter out(argv[1]);
    const long nh = NH;
    out.put("nBias", "<i2", {nh}, nBias, nh * sizeof(int16_t));
    out.put("outMg", "<i2", {nh}, outMg, nh * sizeof(int16_t));
    out.put("outEg", "<i2", {nh}, outEg, nh * sizeof(int16_t));
    std::vector<int16_t> k(2 * nh);
    for (long n = 0; n < nh; n++) { k[n] = outK[0][n]; k[nh + n] = outK[1][n]; }
    out.put("outK", "<i2", {2, nh}, k.data(), k.size() * sizeof(int16_t));

    // Effective first-layer matrix as the forward pass applies it: column (piece, square)
    // = the packed spec column plus the packed occupancy column (tied over the 12 pieces).
    std::vector<int32_t> w1(nh * 768, 0);
    for (int pc = 0; pc < 12; pc++) for (int s = 0; s < 64; s++) for (int part = 0; part < 2; part++) {
        const Col& c = part ? occCol[s] : specCol[pc][s];
        for (uint32_t i = 0; i < c.len; i++) for (int j = 0; j < 8; j++)
            w1[(long)(w1B[c.off + i] * 8 + j) * 768 + pc * 64 + s] += w1V[c.off + i][j];
    }
    out.put("W1", "<i4", {nh, 768}, w1.data(), w1.size() * sizeof(int32_t));

    // The builder's entries as written (unit, piece, square, weight) and (unit, square, weight).
    std::vector<int32_t> spec, occ;
    for (int pc = 0; pc < 12; pc++) for (int s = 0; s < 64; s++)
        for (const Ent& e : tmpSpec[pc][s]) spec.insert(spec.end(), {e.idx, pc, s, e.w});
    for (int s = 0; s < 64; s++) for (const Ent& e : tmpOcc[s]) occ.insert(occ.end(), {e.idx, s, e.w});
    out.put("spec_entries", "<i4", {(long)spec.size() / 4, 4}, spec.data(), spec.size() * sizeof(int32_t));
    out.put("occ_entries", "<i4", {(long)occ.size() / 3, 3}, occ.data(), occ.size() * sizeof(int32_t));

    out.put("psqMg", "<i4", {12, 64}, psqMg, sizeof psqMg);
    out.put("psqEg", "<i4", {12, 64}, psqEg, sizeof psqEg);
    out.put("l2Bias", "<i4", {L2N}, l2Bias, sizeof l2Bias);
    out.put("l2Cap", "<i4", {L2N}, l2Cap, sizeof l2Cap);
    out.put("l2Out", "<i4", {L2N}, l2Out, sizeof l2Out);
    out.put("phaseW", "<i4", {6}, phaseW, sizeof phaseW);
    const int32_t tempo = TEMPO;
    out.put("tempo", "<i4", {1}, &tempo, sizeof tempo);
    out.count("hidden_slots", nh);
    out.count("units", unitCount);
    out.count("author_parameter_count", netParamCount);
    out.count("act_one", ACT_ONE);
    out.finish();
    return 0;
}
