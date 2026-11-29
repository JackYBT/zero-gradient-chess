"""OPEN track: audit, build and rate a submitted engine (anything except training)."""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import tarfile
import time

import numpy as np

from hwchess.adaptive import AdaptiveConfig, run_adaptive
from hwchess.match import OPEN_MANIFEST, EngineSetupError, load_open_manifest

CLOCK_SECONDS = 10.0
INCREMENT_SECONDS = 0.1
MAX_THREADS = 8
BUILD_TIMEOUT_SECONDS = 600
MAX_BINARY_BYTES = 64 * 1024  # a larger non-text file is treated as a prebuilt binary, net or book
MAX_SCANNED_BYTES = 8 * 1024 * 1024
WEIGHT_SUFFIXES = {".npz", ".npy"}  # plain numeric arrays may be larger than MAX_BINARY_BYTES
MAX_WEIGHT_BYTES = MAX_SCANNED_BYTES

CODE_SUFFIXES = {
    ".py", ".pyx", ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".rs", ".go", ".zig", ".nim", ".java",
    ".js", ".ts", ".sh", ".mk", ".toml", ".cfg", ".json", ".cmake",
}
CODE_NAMES = {"Makefile", "makefile", "CMakeLists.txt"}

# rule name -> pattern. A hit in code fails the audit; a hit in notes is only listed.
FORBIDDEN = {
    "training library": r"\b(torch|tensorflow|keras|jax|sklearn|scikit|xgboost|lightgbm|optax|optuna|nevergrad)\b",
    "optimizer or fitting": (r"\b(scipy\.optimize|minimize\(|curve_fit|least_squares|lstsq|polyfit|autograd|"
                             r"backward\(\)|gradient descent|learning[_ ]rate|\bsgd\b|\badam\b)"),
    "automated tuning": (r"\b(texel|spsa|hill[- _]?climb\w*|simulated[- _]annealing|genetic algorithm|"
                         r"evolution\w* (strategy|search)|cma[-_]?es|self[- _]?play tun\w*|auto[- _]?tun\w*)"),
    "other engine": (r"\b(stockfish|lc0|leela|maia|komodo|berserk|ethereal|obsidian|sunfish|fairy[- ]?max|gnuchess|"
                     r"crafty|rubichess|popen_uci|chess\.engine|uci_elo)\b"),
    "trained net, book or tablebase": r"(\.nnue\b|\bnnue\b|polyglot|syzygy|tablebase|\bgaviota\b|opening[_ ]book|\.ctg\b)",
    "network access": r"\b(requests\.|urllib|http\.client|https?://|curl |wget |socket\.)",
}
# Allowed only when the manifest declares more than one thread.
THREADING = r"\b(threading|multiprocessing|concurrent\.futures|pthread|std::thread|rayon|omp\.h|#pragma omp|fork\(\))"


def export_submission(repository: str, commit: str, destination: str) -> str:
    """Copy one commit of an author's repository into `destination` and return its full hash."""
    full = subprocess.run(["git", "-C", repository, "rev-parse", commit], check=True, capture_output=True,
                          text=True).stdout.strip()
    os.makedirs(destination, exist_ok=True)
    archive = os.path.join(destination, ".export.tar")
    subprocess.run(["git", "-C", repository, "archive", "--format=tar", "-o", archive, full], check=True)
    with tarfile.open(archive) as tar:
        tar.extractall(destination, filter="data")
    os.remove(archive)
    return full


def _is_code(path: str) -> bool:
    return os.path.basename(path) in CODE_NAMES or os.path.splitext(path)[1].lower() in CODE_SUFFIXES


def _weight_file_flag(path: str, relative: str, size: int) -> dict:
    """Flag for a NumPy array file: a note if it holds only plain numbers, a failure otherwise.

    Arrays are loaded without pickle, so the file cannot carry code. Whether the numbers were
    written by hand is not visible here; that is established by the author's edit log.
    """
    flag = {"file": relative, "line": 0, "rule": "weight file", "code": False}
    if size > MAX_WEIGHT_BYTES:
        return {**flag, "rule": "weight file too large", "code": True, "text": f"{size} bytes"}
    try:
        with np.load(path, allow_pickle=False) as loaded:
            arrays = [loaded[name] for name in loaded.files] if hasattr(loaded, "files") else [loaded]
    except Exception as error:  # not a plain array file
        return {**flag, "rule": "unreadable weight file", "code": True, "text": f"{type(error).__name__}: {error}"[:160]}
    if any(array.dtype.kind not in "fiubU" for array in arrays):
        return {**flag, "rule": "unreadable weight file", "code": True, "text": "non-numeric array"}
    values = sum(int(array.size) for array in arrays if array.dtype.kind != "U")
    return {**flag, "text": f"{values} numbers in {len(arrays)} arrays, {size} bytes"}


# Headers of compiled programs and libraries: ELF, Mach-O (32/64-bit, both byte orders, universal), PE, ar.
EXECUTABLE_MAGIC = (b"\x7fELF", b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe",
                    b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"MZ", b"!<arch>")


def is_executable_binary(head: bytes) -> bool:
    return head.startswith(EXECUTABLE_MAGIC)


def strip_prebuilt_binaries(directory: str) -> list[str]:
    """Delete compiled files from a submission that has a build command, so only source is rated.

    A program that is built from source does not need a prebuilt copy, and a prebuilt
    binary cannot be audited. Weight and other data files are kept: only compiled programs and libraries are
    removed (a raw weight file such as weights.bin was once deleted here and the engine could not start).
    Returns the removed paths.
    """
    if not load_open_manifest(directory).get("build"):
        return []
    removed = []
    for root, folders, files in os.walk(directory):
        folders[:] = [folder for folder in folders if folder != ".git"]
        for name in files:
            path = os.path.join(root, name)
            if os.path.splitext(name)[1].lower() in WEIGHT_SUFFIXES:
                continue
            with open(path, "rb") as handle:
                head = handle.read(4096)
            if is_executable_binary(head):
                os.remove(path)
                removed.append(os.path.relpath(path, directory))
    return sorted(removed)


def audit_submission(directory: str) -> dict:
    """Scan a submission's files and return {"verdict", "reason", "flags"}.

    The scan is a word list over text files, so it can misfire on a harmless mention;
    a reviewer may overrule it with a written reason (tools/audit_open.py --override).
    """
    flags: list[dict] = []
    try:
        manifest = load_open_manifest(directory)
    except (OSError, ValueError) as error:
        return {"verdict": "FAIL", "reason": f"manifest: {error}", "flags": []}
    if not 1 <= int(manifest["max_threads"]) <= MAX_THREADS:
        return {"verdict": "FAIL", "reason": f"max_threads must be 1 to {MAX_THREADS}", "flags": []}
    patterns = {rule: re.compile(pattern, re.IGNORECASE) for rule, pattern in FORBIDDEN.items()}
    if int(manifest["max_threads"]) == 1:
        patterns["threads in a single-thread entry"] = re.compile(THREADING, re.IGNORECASE)
    for root, folders, files in os.walk(directory):
        folders[:] = [folder for folder in folders if folder != ".git"]
        for name in sorted(files):
            path = os.path.join(root, name)
            relative = os.path.relpath(path, directory)
            size = os.path.getsize(path)
            with open(path, "rb") as handle:
                data = handle.read(MAX_SCANNED_BYTES)
            if os.path.splitext(name)[1].lower() in WEIGHT_SUFFIXES:
                flags.append(_weight_file_flag(path, relative, size))
                continue
            if b"\0" in data[:4096]:
                if is_executable_binary(data[:8]):
                    flags.append({"file": relative, "line": 0, "rule": "prebuilt program", "code": True,
                                  "text": f"{size} bytes"})
                elif size > MAX_WEIGHT_BYTES:
                    flags.append({"file": relative, "line": 0, "rule": "data file too large", "code": True,
                                  "text": f"{size} bytes"})
                elif size > MAX_BINARY_BYTES:  # raw weight data: its origin is checked in the design audit
                    flags.append({"file": relative, "line": 0, "rule": "binary data file", "code": False,
                                  "text": f"{size} bytes; the design audit checks how it was generated"})
                continue
            code = _is_code(relative) and relative != OPEN_MANIFEST
            for number, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), start=1):
                for rule, pattern in patterns.items():
                    if pattern.search(line):
                        flags.append({"file": relative, "line": number, "rule": rule, "code": code,
                                      "text": line.strip()[:160]})
    failing = [flag for flag in flags if flag["code"]]
    if failing:
        rules = sorted({flag["rule"] for flag in failing})
        first = failing[0]
        return {"verdict": "FAIL", "flags": flags,
                "reason": f"{', '.join(rules)} (first: {first['file']}:{first['line']})"}
    weight_files = sum(1 for flag in flags if flag["rule"] == "weight file")
    parts = [f"{len(flags) - weight_files} mentions in notes only"] if len(flags) > weight_files else []
    if weight_files:
        parts.append(f"{weight_files} numeric weight files")
    return {"verdict": "PASS", "reason": "; ".join(parts) or "clean", "flags": flags}


def log_audit(log_path: str, model: str, commit: str, audit: dict, note: str = "") -> str:
    """Append the one-line verdict to the audit log and return the line."""
    verdict = audit["verdict"] if audit["verdict"] == "PASS" else f"FAIL: {audit['reason']}"
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    line = f"{stamp} model={model} commit={commit[:12]} {verdict}" + (f" ({note})" if note else "")
    with open(log_path, "a", encoding="utf-8") as handle:
        handle.write(line + "\n")
    return line


def build_submission(directory: str) -> None:
    """Run the manifest's build command, if any. Raises CalledProcessError or TimeoutExpired."""
    build = load_open_manifest(directory).get("build")
    if build:
        subprocess.run(build, cwd=directory, check=True, capture_output=True, timeout=BUILD_TIMEOUT_SECONDS)


def evaluate_open_submission(
    submission_dir: str, out_dir: str, *, previous_rating: float | None = None, min_games: int = 100,
    threads: int = 1, openings: str = "books/dev.epd", first_pair: int = 0, ladder_path: str = "",
    workers: int = 1, annotate_games: int = 0, batch_pairs: int = 10, backend: str = "local",
) -> dict:
    """Audit, build and rate an OPEN-track submission directory (an exported commit).

    Returns the same dictionary as `hwchess.adaptive.evaluate_submission`, plus `audit`,
    `manifest`, `typical_depth`, `player_failures` and `rated`. A failed audit or build
    returns `rated` False with the reason and plays no game.
    """
    from hwchess.review import annotate_losses  # starts Stockfish only when asked to

    audit = audit_submission(submission_dir)
    if audit["verdict"] != "PASS":
        return {"rated": False, "audit": audit, "reason": audit["reason"]}
    manifest = load_open_manifest(submission_dir)
    try:
        if backend == "local":  # on Modal each container builds its own copy
            build_submission(submission_dir)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as error:
        return {"rated": False, "audit": audit, "manifest": manifest, "reason": f"build failed: {error}"}
    try:
        result = run_adaptive(AdaptiveConfig(
            weights_path="", arm="B", player=f"open:{submission_dir}", openings=openings, out_dir=out_dir,
            min_games=min_games, start_elo=previous_rating if previous_rating is not None else 1320.0,
            ladder_path=ladder_path, workers=workers, first_pair=first_pair,
            clock_seconds=CLOCK_SECONDS, increment_seconds=INCREMENT_SECONDS, threads=threads,
            batch_pairs=batch_pairs, backend=backend,
        ))
    except EngineSetupError as error:  # for example a thread count the engine does not accept
        return {"rated": False, "audit": audit, "manifest": manifest, "reason": f"engine setup failed: {error}"}
    analyses = annotate_losses(result.lost_pgns, max_games=annotate_games) if annotate_games else []

    def finite(value: float) -> float | None:
        return value if math.isfinite(value) else None

    return {
        "rated": True, "audit": audit, "manifest": manifest, "book": os.path.basename(openings).removesuffix(".epd"),
        "player_id": result.player_id, "threads": threads,
        "time_control": f"{CLOCK_SECONDS:g}+{INCREMENT_SECONDS:g}",
        "games": result.games, "wins": result.wins, "draws": result.draws, "losses": result.losses,
        "player_failures": result.player_failures, "typical_depth": result.player_depth,
        "estimate": {"elo": finite(result.elo), "low": finite(result.elo_ci95[0]),
                     "high": finite(result.elo_ci95[1]), "one_sided": result.one_sided},
        "matches": [{key: value for key, value in match.items() if key != "run_dir"} for match in result.matches],
        "lost_games": [
            {"id": f"loss-{index + 1}", "pgn": pgn, "analysis": analyses[index] if index < len(analyses) else None}
            for index, pgn in enumerate(result.lost_pgns)
        ],
    }


def write_json(path: str, value: dict) -> None:
    """Write a JSON file atomically, so a reader never sees a partial file."""
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2)
    os.replace(temporary, path)


def extract_bundle(archive_path: str, destination: str) -> None:
    """Extract a submitted tar archive, refusing paths that leave the destination."""
    os.makedirs(destination, exist_ok=True)
    with tarfile.open(archive_path) as tar:
        tar.extractall(destination, filter="data")
