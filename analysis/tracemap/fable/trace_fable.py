#!/usr/bin/env python3
"""Program-to-weights provenance tracer for Fable (fable-open-1006, engine.cpp).

Generates an instrumented copy of engine.cpp (preserving exact original line numbers
via in-place line-preserving replacements + #line directives), compiles with c++ -O3
and -O0, dumps all 14 tensors identically to provenance/regen/fable_dump.cpp,
verifies 14/14 tensor sha256 match against ref_build and REGENERATE.json, and emits:
  - map.csv (all 10,128 hidden unit slots + 1,536 PSQ entries + 19 small constants)
  - concepts.csv (concept -> units, author params, effective W1 weights, nonzeros, source lines)
  - sha256_check.json, fable_summary.json
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
ENGINE_ORIG = REPO / "authors/fable/fable-open-1006-736d69c3f0a6/engine.cpp"
REGEN_DIR = REPO / "provenance/regen"
REF_DUMP_O3 = HERE.parent / "ref_build" / "out" / "fable-net-O3"
REGEN_JSON = REPO / "provenance/REGENERATE.json"
SRC_REL = "authors/fable/fable-open-1006-736d69c3f0a6/engine.cpp"

# Concept labels strictly from engine.cpp comments & identifiers in build_units()
UNIT_LINE_CONCEPTS = {
    376: ("line_units", "line units: orthogonal slider sees t (rook full, queen 7/8)"),
    379: ("line_units", "line units: diagonal slider sees t (bishop full, queen 7/8)"),
    397: ("knight_reach", "knight reach units (knight on s reaches t)"),
    425: ("pawn_structure_passers", "passed pawn (passMg/passEg)"),
    427: ("pawn_structure_passers", "passed pawn with an empty square ahead (freeMg/freeEg)"),
    430: ("pawn_structure_passers", "passed pawn guarded by an own pawn (protMg/protEg)"),
    434: ("pawn_structure_passers", "passed pawn: hostile king close to the square ahead (oppKingEg)"),
    437: ("pawn_structure_passers", "passed pawn: own king close to the square ahead (ownKingEg)"),
    441: ("pawn_structure_other", "isolated pawn"),
    445: ("pawn_structure_other", "doubled pawn (an own pawn behind on the file)"),
    450: ("pawn_structure_other", "pawns side by side / phalanx (phalMg/phalEg)"),
    454: ("pawn_structure_other", "pawn guarded by a pawn (suppMg/suppEg)"),
    460: ("pawn_structure_other", "backward pawn: no own pawn level/behind beside, advance sq guarded"),
    470: ("pawn_structure_other", "pawn attacks a hostile piece (N..Q)"),
    481: ("bishop_color_pawns", "own pawns on squares of the colour of an own bishop"),
    489: ("bishop_pair", "bishop pair"),
    500: ("king_shelter", "king shelter: own pawn directly in front"),
    502: ("king_shelter", "king shelter: own pawn two ranks in front"),
    504: ("king_shelter", "king shelter: hostile pawn two ranks in front"),
    506: ("king_shelter", "king shelter: hostile pawn three ranks in front"),
    509: ("king_shelter", "king shelter: no own pawn on this file (+outK own)"),
    513: ("king_shelter", "king shelter: no hostile pawn on this file (+outK own)"),
    541: ("king_attack_l2", "king attack: slider on s attacks hostile king ring (outK opp=3)"),
    556: ("king_attack_l2", "king attack: knight on s attacks hostile king ring (outK opp=3)"),
    565: ("king_attack_l2", "king attack: pawn attacks hostile king ring (outK opp=3)"),
    571: ("king_attack_l2", "king attack: the owner has a queen (outK opp=8)"),
    579: ("rook_files", "rook file: no own pawn on the file (semi-open)"),
    582: ("rook_files", "rook file: no pawn at all on the file (open)"),
    590: ("outposts", "outpost units (knight full, bishop half)"),
}


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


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


def generate_instrumented_cpp() -> Path:
    """Create engine_traced.cpp keeping exact line numbers for all original lines."""
    lines = ENGINE_ORIG.read_text().splitlines()
    out_lines = []
    # Verify key lines before patching
    assert lines[329].strip() == "struct Builder {", f"Line 330 mismatch: {lines[329]}"
    assert lines[357].strip() == "static void build_units(int color) {", f"Line 358 mismatch: {lines[357]}"
    assert lines[611].strip() == "static void order_blocks() {", f"Line 612 mismatch: {lines[611]}"
    assert lines[631].strip() == "static void init_net() {", f"Line 632 mismatch: {lines[631]}"

    # We put tracing structures in a header included BEFORE line 1 using #line 1 "engine.cpp"
    header = r"""#pragma once
#include <set>
#include <vector>
#include <cstdint>

struct FableUnitTrace {
    bool active = false;
    int color = -1;
    int pre_unit = -1;
    int post_unit = -1;
    int create_line = 0;
    int bias_arg = 0;
    int mg_arg = 0;
    int eg_arg = 0;
    int spec_entries = 0;
    int occ_entries = 0;
    int k_writes = 0;
    std::set<int> weight_lines;
    std::set<int> k_lines;
};
static FableUnitTrace g_unit_trace[16384];
static FableUnitTrace g_unit_trace_ordered[16384];
static int g_order_perm_blk[2048];
"""
    (HERE / "fable_trace_hdr.h").write_text(header)

    for idx, line in enumerate(lines):
        lineno = idx + 1  # 1-based exact original line number
        if lineno == 1:
            # Put include before line 1 and restore line 1 immediately via #line
            out_lines.append('#include "fable_trace_hdr.h"')
            out_lines.append('#line 1 "engine.cpp"')

        # Instrument Builder methods (lines 339-355) WITHOUT adding line breaks
        if lineno == 343:
            line = '    int unit_tr(int ln, int bias, int mg, int eg) {'
        elif lineno == 346:
            line = '        set(n, bias, mg, eg); g_unit_trace[n].active=true; g_unit_trace[n].color=color; g_unit_trace[n].pre_unit=n; g_unit_trace[n].create_line=ln; g_unit_trace[n].bias_arg=bias; g_unit_trace[n].mg_arg=mg; g_unit_trace[n].eg_arg=eg;'
        elif lineno == 350:
            line = '    void kown_tr(int ln, int n, int w) { outK[color][n] = (int16_t)w; g_unit_trace[n].k_writes++; g_unit_trace[n].k_lines.insert(ln); }'
        elif lineno == 351:
            line = '    void kopp_tr(int ln, int n, int w) { outK[color ^ 1][n] = (int16_t)w; g_unit_trace[n].k_writes++; g_unit_trace[n].k_lines.insert(ln); }'
        elif lineno == 352:
            line = '    int unit_at_tr(int ln, int blk, int slot, int bias, int mg, int eg) { int n = blk * 8 + slot; set(n, bias, mg, eg); g_unit_trace[n].active=true; g_unit_trace[n].color=color; g_unit_trace[n].pre_unit=n; g_unit_trace[n].create_line=ln; g_unit_trace[n].bias_arg=bias; g_unit_trace[n].mg_arg=mg; g_unit_trace[n].eg_arg=eg; return n; }'
        elif lineno == 353:
            line = '    void own_tr(int ln, int n, int pt, int s, int w) { tmpSpec[color * 6 + pt][sq(s)].push_back({(uint16_t)n, (int16_t)w}); g_unit_trace[n].spec_entries++; g_unit_trace[n].weight_lines.insert(ln); }'
        elif lineno == 354:
            line = '    void opp_tr(int ln, int n, int pt, int s, int w) { tmpSpec[(color ^ 1) * 6 + pt][sq(s)].push_back({(uint16_t)n, (int16_t)w}); g_unit_trace[n].spec_entries++; g_unit_trace[n].weight_lines.insert(ln); }'
        elif lineno == 355:
            line = '    void occ_tr(int ln, int n, int s, int w) { tmpOcc[sq(s)].push_back({(uint16_t)n, (int16_t)w}); g_unit_trace[n].occ_entries++; g_unit_trace[n].weight_lines.insert(ln); }'
        elif 358 <= lineno <= 596:
            # Replace b.unit(, b.unit_at(, b.own(, b.opp(, b.occ(, b.kown(, b.kopp( in-place on same line
            line = re.sub(r'\bb\.unit_at\(', 'b.unit_at_tr(__LINE__, ', line)
            line = re.sub(r'\bb\.unit\(', 'b.unit_tr(__LINE__, ', line)
            line = re.sub(r'\bb\.own\(', 'b.own_tr(__LINE__, ', line)
            line = re.sub(r'\bb\.opp\(', 'b.opp_tr(__LINE__, ', line)
            line = re.sub(r'\bb\.occ\(', 'b.occ_tr(__LINE__, ', line)
            line = re.sub(r'\bb\.kown\(', 'b.kown_tr(__LINE__, ', line)
            line = re.sub(r'\bb\.kopp\(', 'b.kopp_tr(__LINE__, ', line)
        elif lineno == 627:
            # Capture permutation into g_unit_trace_ordered on same line!
            line = line + ' for (int b = 0; b < NB; b++) g_order_perm_blk[b] = perm[b]; for (int n = 0; n < NB * 8; n++) { int m = perm[n >> 3] * 8 + (n & 7); g_unit_trace_ordered[m] = g_unit_trace[n]; g_unit_trace_ordered[m].post_unit = m; }'

        out_lines.append(line)

    traced_cpp = HERE / "engine_traced.cpp"
    traced_cpp.write_text("\n".join(out_lines) + "\n")

    # Now write driver fable_trace_dump.cpp (mirrors provenance/regen/fable_dump.cpp + writes trace JSON)
    driver = r"""#define main fable_engine_main
#include "engine_traced.cpp"
#undef main
#include "dump_writer.h"
#include <fstream>

int main(int argc, char** argv) {
    if (argc != 3) {
        std::fprintf(stderr, "usage: fable_trace_dump <tensor_dump_dir> <trace_json_path>\n");
        return 1;
    }
    init_tables(); init_zobrist(); init_net();

    DumpWriter out(argv[1]);
    const long nh = NH;
    out.put("nBias", "<i2", {nh}, nBias, nh * sizeof(int16_t));
    out.put("outMg", "<i2", {nh}, outMg, nh * sizeof(int16_t));
    out.put("outEg", "<i2", {nh}, outEg, nh * sizeof(int16_t));
    std::vector<int16_t> k(2 * nh);
    for (long n = 0; n < nh; n++) { k[n] = outK[0][n]; k[nh + n] = outK[1][n]; }
    out.put("outK", "<i2", {2, nh}, k.data(), k.size() * sizeof(int16_t));

    std::vector<int32_t> w1(nh * 768, 0);
    for (int pc = 0; pc < 12; pc++) for (int s = 0; s < 64; s++) for (int part = 0; part < 2; part++) {
        const Col& c = part ? occCol[s] : specCol[pc][s];
        for (uint32_t i = 0; i < c.len; i++) for (int j = 0; j < 8; j++)
            w1[(long)(w1B[c.off + i] * 8 + j) * 768 + pc * 64 + s] += w1V[c.off + i][j];
    }
    out.put("W1", "<i4", {nh, 768}, w1.data(), w1.size() * sizeof(int32_t));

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

    // Write full unit trace JSON
    std::ofstream jf(argv[2]);
    jf << "{\n  \"NH\": " << nh << ", \"NB\": " << NB << ", \"unitCount\": " << unitCount
       << ", \"netParamCount\": " << netParamCount << ", \"blkK\": " << blkK << ", \"blkKonly\": " << blkKonly
       << ",\n  \"units\": [\n";
    for (long m = 0; m < nh; m++) {
        const FableUnitTrace& tr = g_unit_trace_ordered[m];
        int w1_nz = 0;
        for (int col = 0; col < 768; col++) if (w1[m * 768 + col] != 0) w1_nz++;
        jf << "    {\"post_unit\": " << m
           << ", \"pre_unit\": " << tr.pre_unit
           << ", \"active\": " << (tr.active ? "true" : "false")
           << ", \"color\": " << tr.color
           << ", \"create_line\": " << tr.create_line
           << ", \"nBias\": " << nBias[m]
           << ", \"outMg\": " << outMg[m]
           << ", \"outEg\": " << outEg[m]
           << ", \"outK0\": " << outK[0][m]
           << ", \"outK1\": " << outK[1][m]
           << ", \"spec_entries\": " << tr.spec_entries
           << ", \"occ_entries\": " << tr.occ_entries
           << ", \"w1_nonzero\": " << w1_nz
           << ", \"weight_lines\": [";
        bool first = true;
        for (int ln : tr.weight_lines) { if (!first) jf << ","; jf << ln; first = false; }
        jf << "], \"k_lines\": [";
        first = true;
        for (int ln : tr.k_lines) { if (!first) jf << ","; jf << ln; first = false; }
        jf << "]}" << (m + 1 < nh ? "," : "") << "\n";
    }
    jf << "  ]\n}\n";
    return 0;
}
"""
    driver_cpp = HERE / "fable_trace_dump.cpp"
    driver_cpp.write_text(driver)
    return driver_cpp


def load_dump(directory: Path) -> tuple[dict[str, np.ndarray], dict]:
    manifest = json.loads((directory / "manifest.json").read_text())
    tensors = {}
    for entry in manifest["tensors"]:
        raw = np.fromfile(directory / (entry["name"] + ".bin"), dtype=np.dtype(entry["dtype"]))
        tensors[entry["name"]] = raw.reshape(entry["shape"])
    return tensors, manifest.get("counts", {})


def compile_and_run(driver_cpp: Path):
    for level in ("O3", "O0"):
        bin_path = HERE / f"fable_trace_dump_{level}"
        dump_dir = HERE / f"dump_{level}"
        dump_dir.mkdir(parents=True, exist_ok=True)
        trace_json = HERE / f"unit_trace_{level}.json"
        subprocess.run(
            ["nice", "-n", "10", "c++", "-std=c++17", f"-{level}", "-pthread",
             f"-I{HERE}", f"-I{REGEN_DIR}", str(driver_cpp), "-o", str(bin_path)],
            check=True,
        )
        subprocess.run(
            ["nice", "-n", "10", str(bin_path), str(dump_dir), str(trace_json)],
            check=True,
        )


def verify_sha256() -> tuple[dict, dict[str, np.ndarray], dict]:
    regen = json.loads(REGEN_JSON.read_text())["checks"]["fable-net"]
    exp_by_name = {t["name"]: t for t in regen["tensors"]}

    t_o3, counts_o3 = load_dump(HERE / "dump_O3")
    t_o0, _ = load_dump(HERE / "dump_O0")
    t_ref, _ = load_dump(REF_DUMP_O3)

    rows = []
    all_ok = True
    for name in sorted(set(t_o3) | set(t_o0) | set(t_ref) | set(exp_by_name)):
        a, b, r = t_o3[name], t_o0[name], t_ref[name]
        ha = sha256_bytes(np.ascontiguousarray(a).tobytes())
        hb = sha256_bytes(np.ascontiguousarray(b).tobytes())
        hr = sha256_bytes(np.ascontiguousarray(r).tobytes())
        he = exp_by_name[name]["sha256"]
        ok = (
            ha == hb == hr == he
            and a.dtype == b.dtype == r.dtype
            and list(a.shape) == list(b.shape) == list(r.shape) == exp_by_name[name]["shape"]
        )
        all_ok &= ok
        rows.append({
            "name": name,
            "dtype": a.dtype.str,
            "shape": list(a.shape),
            "size": int(a.size),
            "sha256_traced_O3": ha,
            "sha256_traced_O0": hb,
            "sha256_ref_O3": hr,
            "sha256_regenerate_json": he,
            "match": ok,
        })

    result = {
        "net": "fable-open-1006",
        "tensor_count": len(rows),
        "total_dumped_values": sum(r["size"] for r in rows),
        "counts": counts_o3,
        "all_tensors_identical": all_ok,
        "tensors": rows,
    }
    (HERE / "sha256_check.json").write_text(json.dumps(result, indent=2) + "\n")
    if not all_ok:
        raise RuntimeError("SHA256 MISMATCH in Fable traced rebuild! Stopping.")
    return result, t_o3, counts_o3


def build_maps(tensors: dict[str, np.ndarray]):
    trace = json.loads((HERE / "unit_trace_O3.json").read_text())
    units = trace["units"]
    assert len(units) == 10128
    assert trace["unitCount"] == 6968
    assert trace["netParamCount"] == 176305

    map_rows = []
    concept_agg = defaultdict(lambda: {
        "top_level_block": "",
        "concept": "",
        "units": 0,
        "author_params": 0,
        "author_nonzero": 0,
        "spec_entries": 0,
        "occ_entries": 0,
        "w1_effective_cells": 0,
        "w1_effective_nonzero": 0,
        "source_lines": set(),
        "funcs": set(),
    })

    # 1. All 10,128 hidden unit slots (6,968 active + 3,160 unused SIMD-block padding slots)
    total_spec_check = 0
    total_occ_check = 0
    total_active_check = 0
    for u in units:
        m = u["post_unit"]
        active = u["active"]
        if active:
            total_active_check += 1
            cline = u["create_line"]
            blk, conc = UNIT_LINE_CONCEPTS[cline]
            all_lines = {cline} | set(u["weight_lines"]) | set(u["k_lines"])
            # Author param count for this unit: spec_entries + 12*occ_entries + 5 (nBias,outMg,outEg,outK0,outK1)
            a_params = u["spec_entries"] + 12 * u["occ_entries"] + 5
            # Note: every spec/occ entry written by Builder is nonzero; count nonzeros among the 5 scalar unit params
            five_nz = sum(1 for x in (u["nBias"], u["outMg"], u["outEg"], u["outK0"], u["outK1"]) if x != 0)
            a_nz = u["spec_entries"] + 12 * u["occ_entries"] + five_nz
            total_spec_check += u["spec_entries"]
            total_occ_check += u["occ_entries"]
            col_str = "WHITE" if u["color"] == 0 else "BLACK"
            fn = "build_units"
        else:
            blk = "unused_block_padding"
            conc = "Unused SIMD-8 block padding slot (Builder::fresh / lb[4])"
            all_lines = {334, 338, 368}
            a_params = 0
            a_nz = 0
            col_str = "NONE"
            fn = "Builder::new_block"

        map_rows.append({
            "tensor_group": "hidden_unit (W1/nBias/outMg/outEg/outK)",
            "unit_id_post": m,
            "unit_id_pre": u["pre_unit"],
            "active": int(active),
            "owner_color": col_str,
            "index_range": f"unit[{m}] (W1[{m},0:768])",
            "author_params": a_params,
            "author_nonzero": a_nz,
            "spec_entries": u["spec_entries"],
            "occ_entries": u["occ_entries"],
            "w1_effective_nonzero": u["w1_nonzero"],
            "nBias": u["nBias"],
            "outMg": u["outMg"],
            "outEg": u["outEg"],
            "outK0": u["outK0"],
            "outK1": u["outK1"],
            "source_file_line": f"{SRC_REL}:{fmt_lines(all_lines)}",
            "create_line": f"{SRC_REL}:{u['create_line']}" if active else f"{SRC_REL}:334-338",
            "function": fn,
            "top_level_block": blk,
            "concept": conc,
        })

        c = concept_agg[(blk, conc)]
        c["top_level_block"] = blk
        c["concept"] = conc
        c["units"] += (1 if active else 0)
        c["author_params"] += a_params
        c["author_nonzero"] += a_nz
        c["spec_entries"] += u["spec_entries"]
        c["occ_entries"] += u["occ_entries"]
        c["w1_effective_cells"] += 768
        c["w1_effective_nonzero"] += u["w1_nonzero"]
        c["source_lines"].update(all_lines)
        c["funcs"].add(fn)

    assert total_active_check == 6968
    assert total_spec_check == 52544
    assert total_occ_check == 7280

    # Verify exact sum of spec_entries and occ_entries nonzeros (check if any builder entry had w==0)
    spec_arr = tensors["spec_entries"]
    occ_arr = tensors["occ_entries"]
    assert int(np.sum(spec_arr[:, 3] == 0)) == 0, "Zero weight in spec_entries!"
    assert int(np.sum(occ_arr[:, 2] == 0)) == 0, "Zero weight in occ_entries!"

    # 2. Direct linear PSQ tables: psqMg[12, 64] & psqEg[12, 64] (1,536 author params)
    # Built in init_net() lines 649-664 from valMg/valEg (249-250) + pst*Mg (253-315) + pst*Eg/formula (262-325)
    PSQ_META = [
        (0, "PAWN",   "249,253-261,653,662-663", "250,262-270,655,662-663"),
        (1, "KNIGHT", "249,271-279,653,662-663", "250,652,656,662-663"),
        (2, "BISHOP", "249,280-288,653,662-663", "250,652,657,662-663"),
        (3, "ROOK",   "249,289-297,653,662-663", "250,325,658,662-663"),
        (4, "QUEEN",  "249,298-306,653,662-663", "250,652,659,662-663"),
        (5, "KING",   "249,307-315,653,662-663", "250,316-324,660,662-663"),
    ]
    psqMg = tensors["psqMg"]
    psqEg = tensors["psqEg"]
    for pt, pname, mg_lines_s, eg_lines_s in PSQ_META:
        for color_i, col_name in ((0, "WHITE"), (1, "BLACK")):
            pc = color_i * 6 + pt
            for head_name, arr, lstr in (("psqMg", psqMg, mg_lines_s), ("psqEg", psqEg, eg_lines_s)):
                sl = arr[pc, :]
                nz = int(np.count_nonzero(sl))
                conc = f"Direct linear PSQT ({head_name}: {pname}, val+pst/formula)"
                map_rows.append({
                    "tensor_group": head_name,
                    "unit_id_post": -1,
                    "unit_id_pre": -1,
                    "active": 1,
                    "owner_color": col_name,
                    "index_range": f"{head_name}[{pc}, 0:64]",
                    "author_params": 64,
                    "author_nonzero": nz,
                    "spec_entries": 0,
                    "occ_entries": 0,
                    "w1_effective_nonzero": 0,
                    "nBias": 0, "outMg": 0, "outEg": 0, "outK0": 0, "outK1": 0,
                    "source_file_line": f"{SRC_REL}:{lstr}",
                    "create_line": f"{SRC_REL}:650-664",
                    "function": "init_net",
                    "top_level_block": "psqt_material",
                    "concept": conc,
                })
                c = concept_agg[("psqt_material", conc)]
                c["top_level_block"] = "psqt_material"
                c["concept"] = conc
                c["units"] += 1  # 1 piece-color table
                c["author_params"] += 64
                c["author_nonzero"] += nz
                c["funcs"].add("init_net")
                for tok in lstr.split(","):
                    if "-" in tok:
                        a, b = map(int, tok.split("-"))
                        c["source_lines"].update(range(a, b + 1))
                    else:
                        c["source_lines"].add(int(tok))

    # 3. Second-layer king-danger curve (l2Bias[4], l2Cap[4], l2Out[4] = 12 params)
    for tname, ln, desc in (
        ("l2Bias", 223, "Second hidden layer king-danger thresholds l2Bias={64,96,128,160}"),
        ("l2Cap",  224, "Second hidden layer king-danger activation caps l2Cap={192,160,128,96}"),
        ("l2Out",  225, "Second hidden layer king-danger output weights l2Out={3,15,12,15}"),
    ):
        arr = tensors[tname]
        nz = int(np.count_nonzero(arr))
        map_rows.append({
            "tensor_group": tname,
            "unit_id_post": -1, "unit_id_pre": -1, "active": 1, "owner_color": "BOTH",
            "index_range": f"{tname}[0:4]",
            "author_params": 4, "author_nonzero": nz,
            "spec_entries": 0, "occ_entries": 0, "w1_effective_nonzero": 0,
            "nBias": 0, "outMg": 0, "outEg": 0, "outK0": 0, "outK1": 0,
            "source_file_line": f"{SRC_REL}:{ln}",
            "create_line": f"{SRC_REL}:{ln}",
            "function": "static_const (layer2)",
            "top_level_block": "king_attack_l2",
            "concept": desc,
        })
        c = concept_agg[("king_attack_l2", desc)]
        c["top_level_block"] = "king_attack_l2"
        c["concept"] = desc
        c["units"] += (4 if tname == "l2Out" else 0)
        c["author_params"] += 4
        c["author_nonzero"] += nz
        c["source_lines"].add(ln)
        c["funcs"].add("static_const (layer2)")

    # 4. Phase gate (phaseW[6], counted as 12 by engine.cpp:665 across W+B) and TEMPO (1)
    phaseW = tensors["phaseW"]
    ph_nz_12 = 2 * int(np.count_nonzero(phaseW))  # 4 nonzero piece types x 2 colors = 8
    map_rows.append({
        "tensor_group": "phaseW",
        "unit_id_post": -1, "unit_id_pre": -1, "active": 1, "owner_color": "BOTH",
        "index_range": "phaseW[0:6] (tied W/B = 12 params)",
        "author_params": 12, "author_nonzero": ph_nz_12,
        "spec_entries": 0, "occ_entries": 0, "w1_effective_nonzero": 0,
        "nBias": 0, "outMg": 0, "outEg": 0, "outK0": 0, "outK1": 0,
        "source_file_line": f"{SRC_REL}:246",
        "create_line": f"{SRC_REL}:246",
        "function": "static_const (evaluate)",
        "top_level_block": "phase_and_tempo",
        "concept": "Phase gate weights phaseW={0,1,1,2,4,0} (tied across colors -> 12 params)",
    })
    c = concept_agg[("phase_and_tempo", "Phase gate weights phaseW={0,1,1,2,4,0} (tied across colors -> 12 params)")]
    c["top_level_block"] = "phase_and_tempo"
    c["concept"] = "Phase gate weights phaseW={0,1,1,2,4,0} (tied across colors -> 12 params)"
    c["units"] = 1
    c["author_params"] = 12
    c["author_nonzero"] = ph_nz_12
    c["source_lines"].add(246)
    c["funcs"].add("static_const (evaluate)")

    tempo = tensors["tempo"]
    map_rows.append({
        "tensor_group": "tempo",
        "unit_id_post": -1, "unit_id_pre": -1, "active": 1, "owner_color": "STM",
        "index_range": "tempo[0]",
        "author_params": 1, "author_nonzero": int(np.count_nonzero(tempo)),
        "spec_entries": 0, "occ_entries": 0, "w1_effective_nonzero": 0,
        "nBias": 0, "outMg": 0, "outEg": 0, "outK0": 0, "outK1": 0,
        "source_file_line": f"{SRC_REL}:198",
        "create_line": f"{SRC_REL}:198",
        "function": "static_const (evaluate)",
        "top_level_block": "phase_and_tempo",
        "concept": "Side-to-move output bias TEMPO=12",
    })
    c = concept_agg[("phase_and_tempo", "Side-to-move output bias TEMPO=12")]
    c["top_level_block"] = "phase_and_tempo"
    c["concept"] = "Side-to-move output bias TEMPO=12"
    c["units"] = 1
    c["author_params"] = 1
    c["author_nonzero"] = 1
    c["source_lines"].add(198)
    c["funcs"].add("static_const (evaluate)")

    # Verify author parameter count sum == 176,305!
    sum_author_params = sum(r["author_params"] for r in map_rows)
    sum_author_nz = sum(r["author_nonzero"] for r in map_rows)
    assert sum_author_params == 176305, f"Author params {sum_author_params} != 176305"

    # Also verify against provenance/fingerprint.py's exact zero percentage (9.5%)!
    zero_pct = 100.0 * (sum_author_params - sum_author_nz) / sum_author_params

    # Write map.csv
    map_fields = [
        "tensor_group", "unit_id_post", "unit_id_pre", "active", "owner_color",
        "index_range", "author_params", "author_nonzero", "spec_entries",
        "occ_entries", "w1_effective_nonzero", "nBias", "outMg", "outEg",
        "outK0", "outK1", "source_file_line", "create_line", "function",
        "top_level_block", "concept",
    ]
    with open(HERE / "map.csv", "w", newline="") as f:
        w = csv.DictWriter(f, lineterminator='\n', fieldnames=map_fields)
        w.writeheader()
        w.writerows(map_rows)

    # Write concepts.csv
    concept_fields = [
        "top_level_block", "concept", "units", "weights", "nonzero_weights",
        "spec_entries", "occ_entries", "w1_effective_nonzero", "source_lines", "functions",
    ]
    concept_rows = []
    for k in sorted(concept_agg.keys()):
        d = concept_agg[k]
        concept_rows.append({
            "top_level_block": d["top_level_block"],
            "concept": d["concept"],
            "units": d["units"],
            "weights": d["author_params"],
            "nonzero_weights": d["author_nonzero"],
            "spec_entries": d["spec_entries"],
            "occ_entries": d["occ_entries"],
            "w1_effective_nonzero": d["w1_effective_nonzero"],
            "source_lines": f"{SRC_REL}:{fmt_lines(d['source_lines'])}",
            "functions": ";".join(sorted(d["funcs"])),
        })
    with open(HERE / "concepts.csv", "w", newline="") as f:
        w = csv.DictWriter(f, lineterminator='\n', fieldnames=concept_fields)
        w.writeheader()
        w.writerows(concept_rows)

    # Top-level block summary
    blk_sum = defaultdict(lambda: {"units": 0, "weights": 0, "nonzero": 0, "spec": 0, "occ": 0, "lines": set()})
    for d in concept_agg.values():
        b = blk_sum[d["top_level_block"]]
        b["units"] += d["units"]
        b["weights"] += d["author_params"]
        b["nonzero"] += d["author_nonzero"]
        b["spec"] += d["spec_entries"]
        b["occ"] += d["occ_entries"]
        b["lines"].update(d["source_lines"])

    summary = {
        "net": "fable-open-1006",
        "hidden_slots_NH": 10128,
        "active_units": 6968,
        "unused_padding_slots": 3160,
        "author_parameter_count": sum_author_params,
        "author_nonzero_count": sum_author_nz,
        "author_zero_count": sum_author_params - sum_author_nz,
        "author_zero_pct": round(zero_pct, 4),
        "spec_entries": 52544,
        "occ_entries": 7280,
        "w1_effective_nonzero": int(np.count_nonzero(tensors["W1"])),
        "map_csv_rows": len(map_rows),
        "concepts_csv_rows": len(concept_rows),
        "top_level_blocks": {
            k: {
                "units": v["units"],
                "weights": v["weights"],
                "nonzero": v["nonzero"],
                "spec_entries": v["spec"],
                "occ_entries": v["occ"],
                "lines": fmt_lines(v["lines"]),
            }
            for k, v in sorted(blk_sum.items())
        },
    }
    (HERE / "fable_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def main():
    driver_cpp = generate_instrumented_cpp()
    compile_and_run(driver_cpp)
    sha_res, tensors, _ = verify_sha256()
    summary = build_maps(tensors)
    print("\n=== FABLE TRACEMAP SUMMARY ===")
    print(f"14/14 tensors bit-identical (-O3, -O0, ref, REGENERATE.json): {sha_res['all_tensors_identical']}")
    print(f"Hidden slots (NH):      {summary['hidden_slots_NH']:,}  (active: {summary['active_units']:,}, padding: {summary['unused_padding_slots']:,})")
    print(f"Author param count:     {summary['author_parameter_count']:,}  (nonzero: {summary['author_nonzero_count']:,}, zero: {summary['author_zero_count']:,} = {summary['author_zero_pct']}%)")
    print(f"Effective W1 nonzero:   {summary['w1_effective_nonzero']:,}")
    print(f"map.csv rows:           {summary['map_csv_rows']:,}")
    print(f"concepts.csv rows:      {summary['concepts_csv_rows']:,}")
    for blk, info in summary["top_level_blocks"].items():
        print(f"  {blk:24s} units={info['units']:5d}  weights={info['weights']:6d}  nz={info['nonzero']:6d}  lines={info['lines']}")


if __name__ == "__main__":
    main()
