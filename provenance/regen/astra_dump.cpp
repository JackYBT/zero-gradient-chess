// Dumps the PURE NET tensors of Astra's engine exactly as the engine builds them at startup.
// It includes the author's unmodified pure_network.h (the header engine.cpp includes in the
// default build) and calls the same initPure() that engine.cpp's initBase() calls.
// Build: c++ -std=c++17 -I <entry dir> astra_dump.cpp -o astra_dump ; run: ./astra_dump <out dir>
#include <cmath>
#include <cstdio>
#include "pure_network.h"
#include "dump_writer.h"

int main(int argc, char** argv) {
    if (argc != 2) { std::fprintf(stderr, "usage: astra_dump <output directory>\n"); return 1; }
    initPure();
    DumpWriter out(argv[1]);
    out.put("psqt", "<f4", {768}, psqt, sizeof psqt);
    out.put("w1", "<f4", {16, 768}, w1, sizeof w1);
    out.put("b1", "<f4", {16}, b1, sizeof b1);
    out.put("w2", "<f4", {8, 16}, w2, sizeof w2);
    out.put("b2", "<f4", {8}, b2, sizeof b2);
    out.put("w3", "<f4", {8}, w3, sizeof w3);
    out.put("b3", "<f4", {1}, b3, sizeof b3);
    out.count("parameters", 768 + 16 * 768 + 16 + 8 * 16 + 8 + 8 + 1);
    out.finish();
    return 0;
}
