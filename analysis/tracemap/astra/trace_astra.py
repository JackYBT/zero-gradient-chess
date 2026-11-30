#!/usr/bin/env python3
"""Program-to-weights provenance tracer for Astra (astra-open-0025, pure_network.h).

Instruments a copy of pure_network.h (preserving exact original line numbers 1..33),
compiles with c++ -O3 and -O0, dumps all 7 tensors (13,217 values) identically to
provenance/regen/astra_dump.cpp, verifies 7/7 tensor sha256 match against ref_build
and provenance/REGENERATE.json, and produces:
  - map.csv (all 13,217 values partitioned cleanly with exact line numbers & provenance)
  - concepts.csv
  - sha256_check.json, astra_summary.json
"""
from __future__ import annotations

import csv
import hashlib
import json
import subprocess
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
PURE_ORIG = REPO / "authors/astra/astra-open-0025-a92ac82553b4/pure_network.h"
REGEN_DIR = REPO / "provenance/regen"
REF_DUMP_O3 = HERE.parent / "ref_build" / "out" / "astra-engine-net-O3"
REGEN_JSON = REPO / "provenance/REGENERATE.json"
SEED_NPZ = REPO / "authors/astra/astra-open-0025-a92ac82553b4/weights.npz"
SRC_REL = "authors/astra/astra-open-0025-a92ac82553b4/pure_network.h"

PIECE_NAMES = ["PAWN", "KNIGHT", "BISHOP", "ROOK", "QUEEN", "KING"]
CHANNEL_META = [
    (0, 8,  "1.0,0.6,0.8,0.3,0.2,0.1", -2.0, "cos(1*pi/2*x) + sin(1*pi/2*y)", 0, 2.0),
    (1, 9,  "0.6,1.0,0.7,0.4,0.2,0.1", -1.0, "cos(2*pi/2*x) + sin(1*pi/2*y)", 0, 2.0),
    (2, 10, "0.8,0.5,1.0,0.5,0.3,0.1",  0.0, "cos(3*pi/2*x) + sin(1*pi/2*y)", 1, 1.5),
    (3, 11, "0.5,0.8,0.6,1.0,0.4,0.1",  1.0, "cos(1*pi/2*x) + sin(2*pi/2*y)", 1, 1.5),
    (4, 12, "1.0,0.5,0.7,0.4,0.5,0.2", -2.0, "cos(2*pi/2*x) + sin(2*pi/2*y)", 2, 1.0),
    (5, 13, "0.7,0.8,0.5,0.6,0.3,0.2", -1.0, "cos(3*pi/2*x) + sin(2*pi/2*y)", 2, 1.0),
    (6, 14, "0.8,0.6,0.7,0.3,0.4,0.2",  0.0, "cos(1*pi/2*x) + sin(3*pi/2*y)", 3, 0.75),
    (7, 15, "0.6,0.7,0.8,0.5,0.3,0.2",  1.0, "cos(2*pi/2*x) + sin(3*pi/2*y)", 3, 0.75),
]


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def generate_instrumented_cpp() -> Path:
    lines = PURE_ORIG.read_text().splitlines()
    assert len(lines) == 33, f"Expected 33 lines in pure_network.h, got {len(lines)}"
    assert "static const float psqt[768]=" in lines[3]
    assert "static float w1[16][768]" in lines[4]

    hdr = r"""#pragma once
#include <cstdint>
static int g_w1_line[16][768] = {};
static int g_b1_line[16] = {};
static int g_w2_line[8][16] = {};
static int g_b2_line[8] = {};
static int g_w3_line[8] = {};
static int g_b3_line[1] = {};
"""
    (HERE / "astra_trace_hdr.h").write_text(hdr)

    out_lines = ['#include "astra_trace_hdr.h"', '#line 1 "pure_network.h"']
    for idx, line in enumerate(lines):
        ln = idx + 1
        if ln == 20:
            line = '  int u=2*k+view;b1[u]=bias[k]; g_b1_line[u]=__LINE__;'
        elif ln == 28:
            line = '   w1[u][(c*6+t)*64+sq]=float(channel[k][t]*a*(c==view?1.0:-0.75)); g_w1_line[u][(c*6+t)*64+sq]=__LINE__;'
        elif ln == 30:
            line = '  w2[2*(k/2)+view][u]=1.0f; g_w2_line[2*(k/2)+view][u]=__LINE__;'
        elif ln == 32:
            line = ' for(int j=0;j<8;j++){w3[j]=(j%2?-1.0f:1.0f)*output[j/2]; g_w3_line[j]=__LINE__;}'
        out_lines.append(line)

    traced_h = HERE / "pure_network_traced.h"
    traced_h.write_text("\n".join(out_lines) + "\n")

    driver = r"""#include <cmath>
#include <cstdio>
#include <fstream>
#include "pure_network_traced.h"
#include "dump_writer.h"

int main(int argc, char** argv) {
    if (argc != 3) {
        std::fprintf(stderr, "usage: astra_trace_dump <dump_dir> <trace_json>\n");
        return 1;
    }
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

    std::ofstream jf(argv[2]);
    jf << "{\n  \"w1_lines\": [";
    for (int u = 0; u < 16; u++) {
        jf << (u ? "," : "") << "[";
        for (int f = 0; f < 768; f++) jf << (f ? "," : "") << g_w1_line[u][f];
        jf << "]";
    }
    jf << "],\n  \"b1_lines\": [";
    for (int u = 0; u < 16; u++) jf << (u ? "," : "") << g_b1_line[u];
    jf << "],\n  \"w2_lines\": [";
    for (int j = 0; j < 8; j++) {
        jf << (j ? "," : "") << "[";
        for (int u = 0; u < 16; u++) jf << (u ? "," : "") << g_w2_line[j][u];
        jf << "]";
    }
    jf << "],\n  \"b2_lines\": [";
    for (int j = 0; j < 8; j++) jf << (j ? "," : "") << g_b2_line[j];
    jf << "],\n  \"w3_lines\": [";
    for (int j = 0; j < 8; j++) jf << (j ? "," : "") << g_w3_line[j];
    jf << "],\n  \"b3_lines\": [" << g_b3_line[0] << "]\n}\n";
    return 0;
}
"""
    driver_cpp = HERE / "astra_trace_dump.cpp"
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
        bin_path = HERE / f"astra_trace_dump_{level}"
        dump_dir = HERE / f"dump_{level}"
        dump_dir.mkdir(parents=True, exist_ok=True)
        trace_json = HERE / f"trace_{level}.json"
        subprocess.run(
            ["nice", "-n", "10", "c++", "-std=c++17", f"-{level}",
             f"-I{HERE}", f"-I{REGEN_DIR}", str(driver_cpp), "-o", str(bin_path)],
            check=True,
        )
        subprocess.run(
            ["nice", "-n", "10", str(bin_path), str(dump_dir), str(trace_json)],
            check=True,
        )


def verify_sha256() -> tuple[dict, dict[str, np.ndarray]]:
    regen = json.loads(REGEN_JSON.read_text())["checks"]["astra-engine-net"]
    exp_by_name = {t["name"]: t for t in regen["tensors"]}

    t_o3, counts = load_dump(HERE / "dump_O3")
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
        "net": "astra-open-0025",
        "tensor_count": len(rows),
        "total_values": sum(r["size"] for r in rows),
        "counts": counts,
        "all_tensors_identical": all_ok,
        "tensors": rows,
    }
    (HERE / "sha256_check.json").write_text(json.dumps(result, indent=2) + "\n")
    if not all_ok:
        raise RuntimeError("SHA256 MISMATCH in Astra traced rebuild! Stopping.")
    return result, t_o3


def build_maps(tensors: dict[str, np.ndarray]):
    tr = json.loads((HERE / "trace_O3.json").read_text())
    seed_psqt = np.load(SEED_NPZ, allow_pickle=False)["psqt"]
    psqt = tensors["psqt"]
    w1 = tensors["w1"]
    b1 = tensors["b1"]
    w2 = tensors["w2"]
    b2 = tensors["b2"]
    w3 = tensors["w3"]
    b3 = tensors["b3"]

    map_rows = []
    concept_agg = defaultdict(lambda: {
        "top_level_block": "",
        "concept": "",
        "units": 0,
        "weights": 0,
        "nonzero_weights": 0,
        "explicit_zero_weights": 0,
        "untouched_zero_weights": 0,
        "tensors": set(),
        "lines": set(),
        "funcs": set(),
    })

    def add_row(tname, u_label, idx_range, cnt, nz, exp0, unt0, zkind, lines_set, func, top_blk, conc, unit_inc=0):
        assert nz + exp0 + unt0 == cnt
        l_sorted = sorted(lines_set)
        l_str = f"{SRC_REL}:" + ",".join(str(x) for x in l_sorted)
        map_rows.append({
            "tensor": tname,
            "unit_or_slice": u_label,
            "index_range": idx_range,
            "count": cnt,
            "nonzero_count": nz,
            "explicit_zero_count": exp0,
            "untouched_zero_count": unt0,
            "zero_kind": zkind,
            "source_file_line": l_str,
            "function": func,
            "top_level_block": top_blk,
            "concept": conc,
        })
        c = concept_agg[(top_blk, conc)]
        c["top_level_block"] = top_blk
        c["concept"] = conc
        c["units"] += unit_inc
        c["weights"] += cnt
        c["nonzero_weights"] += nz
        c["explicit_zero_weights"] += exp0
        c["untouched_zero_weights"] += unt0
        c["tensors"].add(tname)
        c["lines"].update(lines_set)
        c["funcs"].add(func)

    # 1. psqt[768]: 12 piece-color planes x 64 squares (literal array at pure_network.h:4)
    seed_matches_total = 0
    for c_i, cname in ((0, "WHITE"), (1, "BLACK")):
        for t_i, pname in enumerate(PIECE_NAMES):
            p0 = (c_i * 6 + t_i) * 64
            p1 = p0 + 64
            sl = psqt[p0:p1]
            nz = int(np.count_nonzero(sl))
            exp0 = 64 - nz
            seed_eq = int(np.sum(sl == seed_psqt[p0:p1]))
            seed_matches_total += seed_eq
            top_blk = f"psqt_{pname.lower()}"
            conc = f"Linear residual PSQT: {pname} ({cname}, literal array; {seed_eq}/64 match prior seed weights.npz)"
            add_row(
                "psqt", f"{cname}_{pname}", f"[{p0}:{p1}]",
                64, nz, exp0, 0,
                "all_nonzero" if exp0 == 0 else "explicit_literal_mixed_zero",
                {4}, "static_const (literal)", top_blk, conc, unit_inc=1,
            )

    # 2. w1[16, 768] & b1[16] & w2[8, 16] (active) & w3[8] grouped by channel k=0..7 and group g=0..3
    w1_lines = np.array(tr["w1_lines"], dtype=np.int32)
    b1_lines = np.array(tr["b1_lines"], dtype=np.int32)
    w2_lines = np.array(tr["w2_lines"], dtype=np.int32)
    w3_lines = np.array(tr["w3_lines"], dtype=np.int32)

    for k, ch_line, ch_vals, bias_v, wave_desc, g, out_v in CHANNEL_META:
        top_blk = f"proj_group_{g}"
        conc = f"Smooth projection channel[{k}] (w={{{ch_vals}}}, bias={bias_v:g}, {wave_desc}, group {g} out=±{out_v:g})"
        for view, vname in ((0, "white_view"), (1, "black_view")):
            u = 2 * k + view
            # w1[u, 0:768] split per (c, t) plane so every piece-type slice is traceable
            for c_i, cname in ((0, "WHITE"), (1, "BLACK")):
                for t_i, pname in enumerate(PIECE_NAMES):
                    p0 = (c_i * 6 + t_i) * 64
                    p1 = p0 + 64
                    sl = w1[u, p0:p1]
                    nz = int(np.count_nonzero(sl))
                    lns = set(int(x) for x in np.unique(w1_lines[u, p0:p1])) | {ch_line, 26, 27}
                    add_row(
                        "w1", f"u{u}_k{k}_{vname}_{cname}_{pname}", f"[{u}, {p0}:{p1}]",
                        64, nz, 64 - nz, 0, "all_nonzero",
                        lns, "initPure", top_blk, conc, unit_inc=(1 if (c_i == 0 and t_i == 0) else 0),
                    )
            # b1[u]
            bnz = int(b1[u] != 0.0)
            b_exp0 = 1 - bnz
            add_row(
                "b1", f"u{u}_k{k}_{vname}", f"[{u}]",
                1, bnz, b_exp0, 0,
                "all_nonzero" if bnz else "explicit_written_zero",
                {17, int(b1_lines[u])}, "initPure", top_blk, conc, unit_inc=0,
            )
            # w2 active cell: j = 2*(k//2) + view
            j = 2 * (k // 2) + view
            assert int(w2_lines[j, u]) == 30 and w2[j, u] == 1.0
            add_row(
                "w2", f"j{j}_from_u{u}_active", f"[{j}, {u}]",
                1, 1, 0, 0, "all_nonzero",
                {30}, "initPure", top_blk, conc, unit_inc=0,
            )

    # w3[0..7] -> grouped into proj_group_0..3
    for j in range(8):
        g = j // 2
        out_v = [2.0, 1.5, 1.0, 0.75][g]
        side = "WHITE (+)" if (j % 2 == 0) else "BLACK (-)"
        top_blk = f"proj_group_{g}"
        conc = f"Layer-2 output head w3 group {g} (output[{g}]=±{out_v:g})"
        add_row(
            "w3", f"j{j}_{side}", f"[{j}]",
            1, int(w3[j] != 0.0), 0, 0, "all_nonzero",
            {18, int(w3_lines[j])}, "initPure", top_blk, conc, unit_inc=1,
        )

    # w2 untouched static-zero entries (112 of 128)
    for j in range(8):
        g = j // 2
        unt_cols = [u for u in range(16) if int(w2_lines[j, u]) == 0]
        assert len(unt_cols) == 14
        assert all(w2[j, u] == 0.0 for u in unt_cols)
        add_row(
            "w2", f"j{j}_untouched_zeros", f"[{j}, cols {unt_cols}]",
            14, 0, 0, 14, "untouched_default_zero",
            {5}, "static_zero_init", "w2_b2_b3_untouched_zeros",
            "Untouched static-zero sparsity in w2[8][16] (evaluate() specializes the 16 ones)",
            unit_inc=0,
        )

    # b2[8] and b3[1] untouched static zeros
    assert all(int(x) == 0 for x in tr["b2_lines"]) and int(np.count_nonzero(b2)) == 0
    assert tr["b3_lines"][0] == 0 and int(np.count_nonzero(b3)) == 0
    add_row(
        "b2", "all_8_untouched", "[0:8]", 8, 0, 0, 8, "untouched_default_zero",
        {5}, "static_zero_init", "w2_b2_b3_untouched_zeros",
        "Untouched static-zero bias b2[8] (never assigned in initPure)", unit_inc=0,
    )
    add_row(
        "b3", "scalar_untouched", "[0]", 1, 0, 0, 1, "untouched_default_zero",
        {5}, "static_zero_init", "w2_b2_b3_untouched_zeros",
        "Untouched static-zero bias b3[1] (never assigned in initPure)", unit_inc=0,
    )

    # Verify exact partition of 13,217 values
    tot = sum(r["count"] for r in map_rows)
    nz_tot = sum(r["nonzero_count"] for r in map_rows)
    exp0_tot = sum(r["explicit_zero_count"] for r in map_rows)
    unt0_tot = sum(r["untouched_zero_count"] for r in map_rows)
    assert tot == 13217, f"Expected 13217, got {tot}"
    assert nz_tot + exp0_tot + unt0_tot == 13217
    actual_nz = sum(int(np.count_nonzero(v)) for v in tensors.values())
    assert nz_tot == actual_nz, f"Nonzero mismatch: {nz_tot} vs {actual_nz}"

    # Write map.csv
    map_fields = [
        "tensor", "unit_or_slice", "index_range", "count", "nonzero_count",
        "explicit_zero_count", "untouched_zero_count", "zero_kind",
        "source_file_line", "function", "top_level_block", "concept",
    ]
    with open(HERE / "map.csv", "w", newline="") as f:
        w = csv.DictWriter(f, lineterminator='\n', fieldnames=map_fields)
        w.writeheader()
        w.writerows(map_rows)

    # Write concepts.csv
    concept_fields = [
        "top_level_block", "concept", "units", "weights", "nonzero_weights",
        "explicit_zero_weights", "untouched_zero_weights", "tensors",
        "source_lines", "functions",
    ]
    concept_rows = []
    for k in sorted(concept_agg.keys()):
        d = concept_agg[k]
        l_sorted = sorted(d["lines"])
        concept_rows.append({
            "top_level_block": d["top_level_block"],
            "concept": d["concept"],
            "units": d["units"],
            "weights": d["weights"],
            "nonzero_weights": d["nonzero_weights"],
            "explicit_zero_weights": d["explicit_zero_weights"],
            "untouched_zero_weights": d["untouched_zero_weights"],
            "tensors": ";".join(sorted(d["tensors"])),
            "source_lines": f"{SRC_REL}:" + ",".join(str(x) for x in l_sorted),
            "functions": ";".join(sorted(d["funcs"])),
        })
    with open(HERE / "concepts.csv", "w", newline="") as f:
        w = csv.DictWriter(f, lineterminator='\n', fieldnames=concept_fields)
        w.writeheader()
        w.writerows(concept_rows)

    blk_sum = defaultdict(lambda: {"units": 0, "weights": 0, "nonzero": 0, "exp0": 0, "unt0": 0, "lines": set()})
    for d in concept_agg.values():
        b = blk_sum[d["top_level_block"]]
        b["units"] += d["units"]
        b["weights"] += d["weights"]
        b["nonzero"] += d["nonzero_weights"]
        b["exp0"] += d["explicit_zero_weights"]
        b["unt0"] += d["untouched_zero_weights"]
        b["lines"].update(d["lines"])

    summary = {
        "net": "astra-open-0025",
        "total_values": tot,
        "nonzero_values": nz_tot,
        "zero_values": tot - nz_tot,
        "zero_pct": round(100.0 * (tot - nz_tot) / tot, 4),
        "explicit_zero_values": exp0_tot,
        "untouched_zero_values": unt0_tot,
        "psqt_matches_unused_seed_npz": seed_matches_total,
        "map_csv_rows": len(map_rows),
        "concepts_csv_rows": len(concept_rows),
        "top_level_blocks": {
            k: {
                "units": v["units"],
                "weights": v["weights"],
                "nonzero": v["nonzero"],
                "explicit_zero": v["exp0"],
                "untouched_zero": v["unt0"],
                "lines": ",".join(str(x) for x in sorted(v["lines"])),
            }
            for k, v in sorted(blk_sum.items())
        },
    }
    (HERE / "astra_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def main():
    driver_cpp = generate_instrumented_cpp()
    compile_and_run(driver_cpp)
    sha_res, tensors = verify_sha256()
    summary = build_maps(tensors)
    print("\n=== ASTRA TRACEMAP SUMMARY ===")
    print(f"7/7 tensors bit-identical (-O3, -O0, ref, REGENERATE.json): {sha_res['all_tensors_identical']}")
    print(f"Total values:           {summary['total_values']:,}  (nonzero: {summary['nonzero_values']:,}, zero: {summary['zero_values']:,} = {summary['zero_pct']}%)")
    print(f"Explicit zeros:         {summary['explicit_zero_values']}  (8 psqt king squares + 4 b1 biases)")
    print(f"Untouched static zeros: {summary['untouched_zero_values']}  (112 w2 + 8 b2 + 1 b3)")
    print(f"PSQT vs unused seed:    {summary['psqt_matches_unused_seed_npz']}/768 identical")
    print(f"map.csv rows:           {summary['map_csv_rows']:,}")
    print(f"concepts.csv rows:      {summary['concepts_csv_rows']:,}")
    for blk, info in summary["top_level_blocks"].items():
        print(f"  {blk:26s} units={info['units']:3d}  weights={info['weights']:5d}  nz={info['nonzero']:5d}  lines={info['lines']}")


if __name__ == "__main__":
    main()
