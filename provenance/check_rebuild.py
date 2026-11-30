"""Build all three published nets and require their recorded tensor SHA-256 values."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent / "regen"))
from regen import compare_tensors, load_dump, load_npz, tensor_record

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    expected = json.loads((ROOT / "provenance/REGENERATE.json").read_text())["checks"]
    compiler = os.environ.get("CXX", "c++")
    with tempfile.TemporaryDirectory(prefix="chess-rebuild-") as directory:
        work = Path(directory)
        neon = next((ROOT / "authors/neon").iterdir())
        shutil.copy2(neon / "make_weights.py", work / "make_weights.py")
        subprocess.run([sys.executable, str(work / "make_weights.py")], cwd=work, check=True,
                       stdout=subprocess.DEVNULL)
        result = compare_tensors(load_npz(work / "weights.npz"), load_npz(neon / "weights.npz"))
        if not result["all_tensors_identical"]:
            raise RuntimeError(f"Neon tensor mismatch: {result['mismatched']}")
        fields = ("name", "dtype", "shape", "sha256")
        neon_hashes = [{field: row[field] for field in fields} for row in result["tensors"]]
        recorded_neon = [{field: row[field] for field in fields} for row in expected["neon"]["tensors"]]
        if neon_hashes != recorded_neon:
            raise RuntimeError("Neon tensors differ from published hashes")
        print(f"neon: {result['tensor_count']} tensor SHA-256 values match", flush=True)
        for model, key in (("astra", "astra-engine-net"), ("fable", "fable-net")):
            entry = next((ROOT / "authors" / model).iterdir())
            regen = ROOT / "provenance/regen"
            executable = work / (model + "-dump")
            subprocess.run([compiler, "-O3", "-std=c++17", "-pthread", "-I" + str(entry),
                            "-I" + str(regen), str(regen / (model + "_dump.cpp")),
                            "-o", str(executable)], check=True)
            output = work / model
            output.mkdir()
            subprocess.run([str(executable), str(output)], check=True)
            tensors, _ = load_dump(output)
            actual = [tensor_record(name, tensors[name]) for name in sorted(tensors)]
            fields = ("name", "dtype", "shape", "sha256")
            recorded = [{field: row[field] for field in fields} for row in expected[key]["tensors"]]
            if actual != recorded:
                mismatches = [row["name"] for row in actual if row not in recorded]
                raise RuntimeError(f"{model} published tensor SHA-256 mismatch: {mismatches}")
            print(f"{model}: {len(actual)} tensor SHA-256 values match", flush=True)


if __name__ == "__main__":
    main()
