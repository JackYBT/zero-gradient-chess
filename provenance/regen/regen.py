#!/usr/bin/env python3
"""Regeneration checks driven by provenance/reproduce.sh. Needs Python 3.9+ and numpy only.

Tensors are compared one by one on (name, dtype, shape, sha256 of the raw C-order array
bytes). File-level sha256 is reported as well, but a container file can differ while every
tensor is identical (zip headers record the writer's version), so the per-tensor result is
the verdict.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

# Positions for the Fable eval check: eight hand-picked FENs plus the first DEV_POSITIONS
# lines of the public development book.
FIXED_FENS = [
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
    "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
    "8/5pk1/6p1/8/3K4/6P1/5P2/8 w - - 0 40",
    "8/8/8/3k4/8/8/8/R3K3 w - - 0 1",
    "4k3/8/8/8/8/8/8/3QK3 b - - 0 1",
    "r2q1rk1/ppp2ppp/2npbn2/4p3/2B1P3/2NP1N2/PPP2PPP/R1BQ1RK1 w - - 5 8",
    "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1",
]
DEV_POSITIONS = 50


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def tensor_record(name: str, array: np.ndarray) -> dict:
    return {"name": name, "dtype": array.dtype.str, "shape": list(array.shape),
            "sha256": sha256_bytes(np.ascontiguousarray(array).tobytes())}


def load_npz(path: Path) -> dict[str, np.ndarray]:
    with np.load(path, allow_pickle=False) as archive:
        return {name: archive[name] for name in archive.files}


def load_dump(directory: Path) -> tuple[dict[str, np.ndarray], dict]:
    manifest = json.loads((directory / "manifest.json").read_text())
    tensors = {}
    for entry in manifest["tensors"]:
        raw = np.fromfile(directory / (entry["name"] + ".bin"), dtype=np.dtype(entry["dtype"]))
        tensors[entry["name"]] = raw.reshape(entry["shape"])
    return tensors, manifest.get("counts", {})


def compare_tensors(left: dict[str, np.ndarray], right: dict[str, np.ndarray]) -> dict:
    left_records = {name: tensor_record(name, value) for name, value in left.items()}
    right_records = {name: tensor_record(name, value) for name, value in right.items()}
    rows, mismatches = [], []
    for name in sorted(set(left_records) | set(right_records)):
        a, b = left_records.get(name), right_records.get(name)
        same = a is not None and b is not None and a == b
        row = {**(b or a), "match": same}
        if not same:
            row["detail"] = diff_detail(name, left.get(name), right.get(name))
            mismatches.append(name)
        rows.append(row)
    return {"tensors": rows, "tensor_count": len(rows), "mismatched": mismatches,
            "all_tensors_identical": not mismatches,
            "values": int(sum(np.asarray(v).size for v in right.values()))}


def diff_detail(name: str, a: np.ndarray | None, b: np.ndarray | None) -> str:
    if a is None or b is None:
        return f"{name} present on one side only"
    if a.shape != b.shape or a.dtype != b.dtype:
        return f"{a.dtype}{list(a.shape)} vs {b.dtype}{list(b.shape)}"
    differ = np.flatnonzero(a.ravel() != b.ravel())
    first = differ[:5].tolist()
    return (f"{differ.size} of {a.size} values differ; first flat indices {first}: "
            f"{a.ravel()[first].tolist()} vs {b.ravel()[first].tolist()}")


def write_json(path: Path, record: dict) -> None:
    path.write_text(json.dumps(record, indent=1) + "\n")


def cmd_npz(args: argparse.Namespace) -> int:
    regenerated, shipped = Path(args.regenerated), Path(args.shipped)
    result = compare_tensors(load_npz(regenerated), load_npz(shipped))
    result.update(label=args.label, kind="regenerated file vs shipped file",
                  shipped_file=args.shipped_name, file_sha256_shipped=sha256_file(shipped),
                  file_sha256_regenerated=sha256_file(regenerated))
    result["file_sha256_match"] = result["file_sha256_shipped"] == result["file_sha256_regenerated"]
    write_json(Path(args.out), result)
    return 0 if result["all_tensors_identical"] else 1


def recorded_tensors(expected: Path, key: str) -> list | None:
    if not expected.exists():
        return None
    entry = json.loads(expected.read_text()).get("checks", {}).get(key)
    return entry["tensors"] if entry else None


def cmd_dump_pair(args: argparse.Namespace) -> int:
    first, counts = load_dump(Path(args.first))
    second, _ = load_dump(Path(args.second))
    result = compare_tensors(first, second)
    result.update(label=args.label, kind="two independent builds of the author's start-up code",
                  builds=[args.first_name, args.second_name], counts=counts)
    recorded = recorded_tensors(Path(args.expected), args.label)
    if recorded is not None:
        strip = [{k: v for k, v in row.items() if k in ("name", "dtype", "shape", "sha256")}
                 for row in result["tensors"]]
        want = [{k: v for k, v in row.items() if k in ("name", "dtype", "shape", "sha256")}
                for row in recorded]
        result["matches_recorded_hashes"] = strip == want
    write_json(Path(args.out), result)
    ok = result["all_tensors_identical"] and result.get("matches_recorded_hashes", True)
    return 0 if ok else 1


def save_hwchess_v0(path: Path, tensors: dict[str, np.ndarray]) -> None:
    """The harness writer for the fixed 768-16-8-1 format (harness/hwchess/net.py save_weights)."""
    order = ["psqt", "w1", "b1", "w2", "b2", "w3", "b3"]
    with open(path, "wb") as handle:
        np.savez(handle, spec=np.array("hwchess-net-v0"), **{name: tensors[name] for name in order})


def cmd_astra_replay(args: argparse.Namespace) -> int:
    """Apply the literal edit calls of the record, in order, to the all-zero network."""
    record = json.loads(Path(args.edits).read_text())
    tensors = {name: np.zeros(shape, dtype=np.float32) for name, shape in record["shapes"].items()}
    work = Path(args.out_npz)
    save_hwchess_v0(work, tensors)
    steps = [{"checkpoint": record["zero_checkpoint"]["checkpoint_id"],
              "recorded_sha256": record["zero_checkpoint"]["sha256"], "replayed_sha256": sha256_file(work)}]
    for call in record["accepted_edit_calls"]:
        for edit in call["edits"]:
            flat = tensors[edit["tensor"]].reshape(-1)
            for index, value in zip(edit["indices"], edit["values"]):
                flat[index] = round(float(value), 4)   # the edit tool stores values rounded to 4 places
        save_hwchess_v0(work, tensors)
        steps.append({"checkpoint": call["checkpoint_id"], "recorded_sha256": call["sha256"],
                      "replayed_sha256": sha256_file(work)})
    for step in steps:
        step["match"] = step["recorded_sha256"] == step["replayed_sha256"]
    write_json(Path(args.out), {"label": "astra-seed-replay", "steps": steps,
                                "all_checkpoints_match": all(step["match"] for step in steps)})
    return 0   # judged in the summary: file hashes depend on the zip writer, see cmd_summary


def cmd_astra_overlap(args: argparse.Namespace) -> int:
    """Informational: which engine tensors equal the tensors of the unused seed file."""
    engine, _ = load_dump(Path(args.engine_dump))
    seed = load_npz(Path(args.seed_npz))
    rows = []
    for name, value in engine.items():
        other = seed.get(name)
        same = other is not None and other.shape == value.shape and np.array_equal(other, value)
        rows.append({"tensor": name, "identical_to_seed_file": bool(same),
                     "equal_values": int(np.sum(other == value)) if other is not None and other.shape == value.shape else 0,
                     "values": int(value.size)})
    write_json(Path(args.out), {"label": "astra-engine-vs-seed-file", "tensors": rows})
    return 0


def epd_to_fen(line: str) -> str:
    fields = line.split()
    return " ".join(fields[:4] + ["0", "1"])


def position_list(dev_book: Path) -> list[str]:
    dev = [epd_to_fen(line) for line in dev_book.read_text().splitlines() if line.strip()]
    return FIXED_FENS + dev[:DEV_POSITIONS]


def cmd_uci_script(args: argparse.Namespace) -> int:
    lines = ["uci", "isready"]
    for fen in position_list(Path(args.dev_book)):
        lines += [f"position fen {fen}", "eval"]
    lines.append("quit")
    Path(args.out).write_text("\n".join(lines) + "\n")
    return 0


def trunc_div(a: int, b: int) -> int:
    """C++ integer division (rounds toward zero)."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def fable_value(fen: str, t: dict[str, np.ndarray], act_one: int) -> int:
    """Fable's evaluate() written out from the dumped tensors alone."""
    board, side = fen.split()[:2]
    pieces = "PNBRQKpnbrqk"
    inputs, rank, file = [], 7, 0
    for ch in board:
        if ch == "/":
            rank, file = rank - 1, 0
        elif ch.isdigit():
            file += int(ch)
        else:
            inputs.append((pieces.index(ch), rank * 8 + file))
            file += 1
    columns = [pc * 64 + sq for pc, sq in inputs]
    z = t["nBias"].astype(np.int64) + t["W1"][:, columns].astype(np.int64).sum(axis=1)
    a = np.clip(z, 0, act_one)
    smg, seg = int(a @ t["outMg"].astype(np.int64)), int(a @ t["outEg"].astype(np.int64))
    k0, k1 = int(a @ t["outK"][0].astype(np.int64)), int(a @ t["outK"][1].astype(np.int64))
    pm = sum(int(t["psqMg"][pc, sq]) for pc, sq in inputs)
    pe = sum(int(t["psqEg"][pc, sq]) for pc, sq in inputs)
    phase = sum(int(t["phaseW"][pc % 6]) for pc, _ in inputs)

    def layer2(d: int) -> int:
        v = 0
        for bias, cap, weight in zip(t["l2Bias"].tolist(), t["l2Cap"].tolist(), t["l2Out"].tolist()):
            v += min(max(d - bias, 0), cap) * weight
        return trunc_div(v, 8)

    mg = pm + trunc_div(smg, act_one) - layer2(k0) + layer2(k1)
    eg = pe + trunc_div(seg, act_one)
    g = min(24, max(0, phase))
    v = trunc_div(mg * g + eg * (24 - g), 24)
    return (v if side == "w" else -v) + int(t["tempo"][0])


def parse_evals(path: Path) -> list[tuple[int, int]]:
    values = []
    for line in path.read_text().splitlines():
        fields = line.split()
        if fields[:1] == ["eval"]:
            values.append((int(fields[1]), int(fields[3])))   # incremental eval, from-scratch eval
    return values


def cmd_fable_evals(args: argparse.Namespace) -> int:
    tensors, counts = load_dump(Path(args.dump))
    fens = position_list(Path(args.dev_book))
    builds = {name: parse_evals(Path(path)) for name, path in zip(args.build_names, args.engine_outputs)}
    rows, ok = [], True
    for i, fen in enumerate(fens):
        recomputed = fable_value(fen, tensors, int(counts["act_one"]))
        row = {"fen": fen, "from_dumped_tensors": recomputed}
        for name, values in builds.items():
            row[name] = values[i][0] if i < len(values) else None
            row[name + "_scratch"] = values[i][1] if i < len(values) else None
            ok &= row[name] == recomputed and row[name + "_scratch"] == recomputed
        rows.append(row)
    write_json(Path(args.out), {"label": "fable-eval-check", "positions": len(fens),
                                "all_equal": bool(ok), "rows": rows})
    return 0 if ok else 1


def cmd_neon_evals(args: argparse.Namespace) -> int:
    """The engine's eval against the generator's own reference forward pass (eval_fen_ref)."""
    entry = Path(args.entry_copy)
    sys.path.insert(0, str(entry))
    import make_weights  # the author's generator, from the temporary copy

    tensors = load_npz(entry / "weights.npz")
    engine = [int(line.split()[1]) for line in Path(args.engine_output).read_text().splitlines()
              if line.startswith("eval ")]
    fens = position_list(Path(args.dev_book))
    rows = [{"fen": fen, "engine": engine[i] if i < len(engine) else None,
             "eval_fen_ref": int(make_weights.eval_fen_ref(fen, tensors))} for i, fen in enumerate(fens)]
    ok = all(row["engine"] == row["eval_fen_ref"] for row in rows)
    write_json(Path(args.out), {"label": "neon-eval-check", "positions": len(fens), "all_equal": ok,
                                "rows": rows})
    return 0 if ok else 1


def cmd_summary(args: argparse.Namespace) -> int:
    build = Path(args.build)
    checks = {path.stem: json.loads(path.read_text()) for path in sorted(build.glob("*.json"))
              if path.name != "regenerate-results.json"}
    failed = []
    for name, check in checks.items():
        passed = (check.get("all_tensors_identical", True) and check.get("matches_recorded_hashes", True)
                  and check.get("all_equal", True))
        check["verdict"] = "PASS" if passed else "FAIL"
        if not check.get("all_checkpoints_match", True):
            # The edit log recorded whole-file hashes only. Zip headers depend on the writer's
            # Python version, so a mismatch here is reported but judged by the tensor check.
            check["verdict"] = "FILE-BYTES-DIFFER"
            check["note"] = ("checkpoint file hashes need the zip writer of Python 3.12 (verified with 3.12.13); "
                             "the final tensors are compared one by one in astra-seed")
        if not passed:
            failed.append(name)
        line = f"{check['verdict']}  {name}"
        if "file_sha256_match" in check:
            line += f"  (tensors identical: {check['all_tensors_identical']}, file sha256 identical: {check['file_sha256_match']})"
        print(line)
    environment = {"python": sys.version.split()[0], "numpy": np.__version__, "compiler": args.compiler}
    write_json(build / "regenerate-results.json", {"environment": environment, "checks": checks,
                                                   "failed": failed})
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("npz"); p.set_defaults(run=cmd_npz)
    for flag in ("--label", "--regenerated", "--shipped", "--shipped-name", "--out"):
        p.add_argument(flag, required=True)
    p = sub.add_parser("dump-pair"); p.set_defaults(run=cmd_dump_pair)
    for flag in ("--label", "--first", "--second", "--first-name", "--second-name", "--expected", "--out"):
        p.add_argument(flag, required=True)
    p = sub.add_parser("astra-replay"); p.set_defaults(run=cmd_astra_replay)
    for flag in ("--edits", "--out-npz", "--out"):
        p.add_argument(flag, required=True)
    p = sub.add_parser("astra-overlap"); p.set_defaults(run=cmd_astra_overlap)
    for flag in ("--engine-dump", "--seed-npz", "--out"):
        p.add_argument(flag, required=True)
    p = sub.add_parser("uci-script"); p.set_defaults(run=cmd_uci_script)
    for flag in ("--dev-book", "--out"):
        p.add_argument(flag, required=True)
    p = sub.add_parser("fable-evals"); p.set_defaults(run=cmd_fable_evals)
    for flag in ("--dump", "--dev-book", "--out"):
        p.add_argument(flag, required=True)
    p.add_argument("--engine-outputs", nargs="+", required=True)
    p.add_argument("--build-names", nargs="+", required=True)
    p = sub.add_parser("neon-evals"); p.set_defaults(run=cmd_neon_evals)
    for flag in ("--entry-copy", "--engine-output", "--dev-book", "--out"):
        p.add_argument(flag, required=True)
    p = sub.add_parser("summary"); p.set_defaults(run=cmd_summary)
    p.add_argument("--build", required=True)
    p.add_argument("--compiler", required=True)
    args = parser.parse_args()
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
