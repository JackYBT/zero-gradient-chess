#!/usr/bin/env python3
"""Weight-value fingerprint of the hand-set nets against trained nets.

    sh provenance/reproduce.sh                  # writes the start-up tensors to provenance/build/
    python3 provenance/fingerprint.py PATH/TO/nn-37f18f62d772.nnue

The public net is NOT shipped. It is Stockfish 17.1's small network (EvalFileDefaultNameSmall
in src/evaluate.h at tag sf_17.1), downloadable from https://tests.stockfishchess.org/api/nn/<name>.
It is parsed by the reader below, written against the sf_17.1 source (nnue_common.h,
network.cpp, nnue_feature_transformer.h, nnue_architecture.h, layers/affine_transform*.h).

Writes fingerprint_hist.png, fingerprint_hist.svg and fingerprint.json next to this file.
Needs numpy and matplotlib.
"""
from __future__ import annotations

import os

for _var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_var, "1")   # single-threaded linear algebra

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BUILD = HERE / "build"
NEON_NPZ = ROOT / "authors/neon/neon-open-0029-1d9517f37693/weights.npz"
ASTRA_SEED_NPZ = ROOT / "authors/astra/astra-open-0025-a92ac82553b4/weights.npz"
CONTROL_NPZ = HERE / "control/gradient-trained-control-13k.npz"
PUBLIC_URL = "https://tests.stockfishchess.org/api/nn/{name}"

ROUND_STEP = 0.125       # "round" = an exact multiple of 1/8 in the net's stored units
FINE_STEP = 2.0 ** -10   # short binary fractions, which every k/16 or k/64 grid contains
TOP_K = 10
NULL_SEED = 0            # seed of the permutation null (analysis only; no net uses randomness)

# Stockfish 17.1 small net layout (nnue_architecture.h, half_ka_v2_hm.h, nnue_common.h).
SF_VERSION = 0x7AF32F20
SF_FEATURE_HASH = 0x7F234CB8
SF_L1, SF_L2, SF_L3 = 128, 15, 32
SF_INPUTS = 64 * 11 * 64 // 2          # HalfKAv2_hm: 32 king buckets x 704 piece-squares
SF_PS = 704
SF_BUCKETS = SF_INPUTS // SF_PS
SF_PSQT_BUCKETS = 8
SF_LAYER_STACKS = 8
SF_SIMD = 32                            # MaxSimdWidth: affine inputs are padded to multiples of 32
LEB128_MAGIC = b"COMPRESSED_LEB128"
# Nominal dequantisation scales, used only for the exact-equality test: feature-transformer
# activations saturate at 127; affine weights carry 2^WeightScaleBits = 64; affine biases
# carry 127 * 64; PSQT outputs are divided by OutputScale = 16.
SF_SCALE = {"ft_bias": 127.0, "ft_weight": 127.0, "psqt": 16.0, "fc_bias": 127.0 * 64, "fc_weight": 64.0}


# ------------------------------------------------------------------ public net reader
class Reader:
    def __init__(self, data: bytes) -> None:
        self.data, self.pos = data, 0

    def take(self, size: int) -> bytes:
        if self.pos + size > len(self.data):
            raise ValueError("truncated network file")
        chunk = self.data[self.pos:self.pos + size]
        self.pos += size
        return chunk

    def u32(self) -> int:
        return struct.unpack("<I", self.take(4))[0]

    def array(self, dtype: str, count: int) -> np.ndarray:
        return np.frombuffer(self.take(np.dtype(dtype).itemsize * count), dtype=dtype).copy()

    def leb128(self, dtype: str, count: int) -> np.ndarray:
        if self.take(len(LEB128_MAGIC)) != LEB128_MAGIC:
            raise ValueError("missing LEB128 block marker")
        raw = np.frombuffer(self.take(self.u32()), dtype=np.uint8).astype(np.int64)
        ends = np.flatnonzero((raw & 0x80) == 0)
        if ends.size != count or ends[-1] != raw.size - 1:
            raise ValueError(f"LEB128 block holds {ends.size} values, expected {count}")
        starts = np.concatenate(([0], ends[:-1] + 1))
        group = np.repeat(np.arange(count), ends - starts + 1)
        shift = 7 * (np.arange(raw.size) - starts[group])
        values = np.zeros(count, dtype=np.int64)
        np.add.at(values, group, (raw & 0x7F) << shift)
        width = 7 * (ends - starts + 1)
        negative = (raw[ends] & 0x40) != 0
        values[negative] -= np.left_shift(1, width[negative])
        info = np.iinfo(dtype)
        if values.min() < info.min or values.max() > info.max:
            raise ValueError("LEB128 value out of range")
        return values.astype(dtype)


def read_stockfish_small(path: Path) -> dict[str, np.ndarray]:
    r = Reader(path.read_bytes())
    if r.u32() != SF_VERSION:
        raise ValueError("not a Stockfish NNUE file of the expected version")
    r.u32()                                   # network hash
    description = r.take(r.u32()).decode("utf-8", "replace")
    if r.u32() != SF_FEATURE_HASH ^ (SF_L1 * 2):
        raise ValueError("feature transformer hash does not match HalfKAv2_hm with L1=128")
    t = {"ft_bias": r.leb128("<i2", SF_L1),
         "ft_weight": r.leb128("<i2", SF_L1 * SF_INPUTS).reshape(SF_INPUTS, SF_L1),
         "psqt": r.leb128("<i4", SF_PSQT_BUCKETS * SF_INPUTS).reshape(SF_INPUTS, SF_PSQT_BUCKETS)}
    layers = [("fc0", SF_L1, SF_L2 + 1), ("fc1", SF_L2 * 2, SF_L3), ("fc2", SF_L3, 1)]
    for stack in range(SF_LAYER_STACKS):
        r.u32()                               # layer-stack hash
        for name, n_in, n_out in layers:
            padded = -(-n_in // SF_SIMD) * SF_SIMD
            t[f"s{stack}_{name}_bias"] = r.array("<i4", n_out)
            weights = r.array("<i1", n_out * padded).reshape(n_out, padded)
            if np.any(weights[:, n_in:]):
                raise ValueError("nonzero padding column")
            t[f"s{stack}_{name}_weight"] = weights[:, :n_in]   # padding columns dropped
    if r.pos != len(r.data):
        raise ValueError(f"{len(r.data) - r.pos} trailing bytes")
    t["_description"] = np.array(description)
    return t


# ------------------------------------------------------------------ hand-set and control nets
def load_npz(path: Path) -> dict[str, np.ndarray]:
    with np.load(path, allow_pickle=False) as archive:
        return {name: archive[name] for name in archive.files if name != "spec"}


def load_dump(directory: Path) -> tuple[dict[str, np.ndarray], dict]:
    manifest = json.loads((directory / "manifest.json").read_text())
    tensors = {e["name"]: np.fromfile(directory / (e["name"] + ".bin"), dtype=e["dtype"]).reshape(e["shape"])
               for e in manifest["tensors"]}
    return tensors, manifest["counts"]


def neon() -> tuple[np.ndarray, np.ndarray, str]:
    t = load_npz(NEON_NPZ)
    weights = {k: v for k, v in t.items() if not k.startswith("l2_")}   # l2_* are edge/index lists
    values = np.concatenate([v.ravel().astype(np.float64) for v in weights.values()])
    vectors = [t["W_lin"].T, t["W1_ray"].T, t["W1_psq"].T, t["W1_pstruct"].T,
               t["W1_k"].transpose(0, 2, 1).reshape(-1, 768)]
    note = (f"{len(weights)} weight tensors of weights.npz; the {len(t) - len(weights)} l2_* tensors "
            "(edge pointers, destinations, plane/ray ids, flags) are index lists and are excluded")
    return values, np.concatenate(vectors).astype(np.float64), note


def hwchess_v0(t: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    values = np.concatenate([t[k].ravel().astype(np.float64) for k in ("psqt", "w1", "b1", "w2", "b2", "w3", "b3")])
    return values, np.vstack([t["psqt"][None, :], t["w1"]]).astype(np.float64)


def astra_engine() -> tuple[np.ndarray, np.ndarray, str]:
    t, _ = load_dump(BUILD / "astra-engine-net-O3")
    values, vectors = hwchess_v0(t)
    return values, vectors, "psqt, w1, b1, w2, b2, w3, b3 as built by initPure() (13,217 values)"


def astra_seed() -> tuple[np.ndarray, np.ndarray, str]:
    values, vectors = hwchess_v0(load_npz(ASTRA_SEED_NPZ))
    return values, vectors, "the shipped weights.npz (literal tool edits; not read by the engine)"


def control() -> tuple[np.ndarray, np.ndarray, str]:
    values, vectors = hwchess_v0(load_npz(CONTROL_NPZ))
    return values, vectors, "same 768-16-8-1 format as Astra's net, fitted with Adam"


def fable() -> tuple[np.ndarray, np.ndarray, str]:
    t, counts = load_dump(BUILD / "fable-net-O3")
    spec, occ = t["spec_entries"], t["occ_entries"]
    used = np.zeros(t["nBias"].size, dtype=bool)
    used[spec[:, 0]] = True
    used[occ[:, 0]] = True
    per_unit = [t[k][used] for k in ("nBias", "outMg", "outEg")] + [t["outK"][0][used], t["outK"][1][used]]
    parts = [spec[:, 3], np.repeat(occ[:, 2], 12)] + per_unit + [
        t["psqMg"].ravel(), t["psqEg"].ravel(), np.tile(t["phaseW"], 2), t["tempo"],
        t["l2Bias"], t["l2Cap"], t["l2Out"]]
    values = np.concatenate([p.astype(np.float64) for p in parts])
    if values.size != counts["author_parameter_count"] or used.sum() != counts["units"]:
        raise ValueError("Fable parameter recount does not match the engine's own count")
    vectors = np.vstack([t["W1"][used], t["psqMg"].reshape(1, -1), t["psqEg"].reshape(1, -1)]).astype(np.float64)
    note = ("the engine's declared parameters: builder-written first-layer entries (tied occupancy "
            "weights counted once per piece, as the engine counts them), five per-unit values, PSQ "
            "tables, phase, tempo and second-layer constants")
    return values, vectors, note


# ------------------------------------------------------------------ statistics
def value_stats(values: np.ndarray) -> dict:
    nonzero = values[values != 0]
    distinct, counts = np.unique(nonzero, return_counts=True)
    top = np.sort(counts)[::-1][:TOP_K].sum()
    return {"values": int(values.size), "zero_share": float(1 - nonzero.size / values.size),
            "distinct_values": int(distinct.size + (nonzero.size < values.size)),
            "top10_nonzero_share": float(top / max(nonzero.size, 1)),
            "round_share_of_nonzero": float(np.mean(np.mod(nonzero, ROUND_STEP) == 0)) if nonzero.size else 0.0,
            "integer_share_of_nonzero": float(np.mean(np.mod(nonzero, 1.0) == 0)) if nonzero.size else 0.0}


def ks_statistic(a: np.ndarray, b: np.ndarray) -> float:
    a, b = np.sort(a), np.sort(b)
    grid = np.concatenate([a, b])
    return float(np.max(np.abs(np.searchsorted(a, grid, side="right") / a.size
                               - np.searchsorted(b, grid, side="right") / b.size)))


def standardised_nonzero(values: np.ndarray) -> np.ndarray:
    nonzero = values[values != 0]
    return (nonzero - nonzero.mean()) / nonzero.std()


def public_dequantised(t: dict[str, np.ndarray]) -> np.ndarray:
    parts = []
    for name, array in t.items():
        if name.startswith("_"):
            continue
        key = name if name in SF_SCALE else ("fc_bias" if name.endswith("_bias") else "fc_weight")
        parts.append((array.astype(np.float64) / SF_SCALE[key]).astype(np.float32).ravel())
    return np.unique(np.concatenate(parts))


def exact_equal_nonround(values: np.ndarray, public_set: np.ndarray) -> dict:
    """Exact float32 equality of the net's non-round values with dequantised public values."""
    out = {}
    for key, step in (("not_multiple_of_1/8", ROUND_STEP), ("not_multiple_of_1/1024", FINE_STEP)):
        nonround = values[np.mod(values, step) != 0].astype(np.float32)
        hits = np.isin(nonround, public_set)
        out[key] = {"values": int(nonround.size), "equal_count": int(hits.sum()),
                    "equal_share": float(hits.mean()) if nonround.size else None,
                    "distinct_equal_values": sorted(float(x) for x in np.unique(nonround[hits]))}
    return out


# ------------------------------------------------------------------ aligned correlation
def to_halfka_planes(vectors: np.ndarray) -> np.ndarray:
    """768 inputs (own/White P N B R Q K, then opponent/Black) -> Stockfish's 11 x 64 planes."""
    planes = vectors.reshape(-1, 12, 64)
    out = np.zeros((planes.shape[0], 11, 64))
    for piece in range(5):
        out[:, 2 * piece] = planes[:, piece]
        out[:, 2 * piece + 1] = planes[:, 6 + piece]
    out[:, 10] = planes[:, 5] + planes[:, 11]          # HalfKAv2_hm has one plane for both kings
    return out


def orientations(planes: np.ndarray) -> list[np.ndarray]:
    """Identity, file mirror, rank flip with colours swapped, and both."""
    swap = np.array([1, 0, 3, 2, 5, 4, 7, 6, 9, 8, 10])
    squares = np.arange(64)
    variants = []
    for flip_colour in (False, True):
        base = planes[:, swap][:, :, squares ^ 56] if flip_colour else planes
        for mirror in (0, 7):
            variants.append(base[:, :, squares ^ mirror])
    return [v.reshape(v.shape[0], -1) for v in variants]


def unit_rows(matrix: np.ndarray, centre_planes: bool) -> np.ndarray:
    m = matrix.reshape(matrix.shape[0], 11, 64)
    m = m - m.mean(axis=2, keepdims=True) if centre_planes else m
    m = m.reshape(matrix.shape[0], -1)
    m = m - m.mean(axis=1, keepdims=True)
    norm = np.linalg.norm(m, axis=1)
    keep = norm > 1e-12
    return m[keep] / norm[keep][:, None]


def max_abs_corr(hand: np.ndarray, public: np.ndarray, centre: bool, chunk: int = 2048) -> tuple[float, int]:
    p = unit_rows(public, centre)
    best, used = 0.0, 0
    for variant in orientations(to_halfka_planes(hand)):
        h = unit_rows(variant, centre)
        used = h.shape[0]
        for start in range(0, h.shape[0], chunk):
            best = max(best, float(np.abs(h[start:start + chunk] @ p.T).max()))
    return best, used


def permuted(vectors: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    return rng.permuted(vectors, axis=1)


def public_vectors(t: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    ft = t["ft_weight"].reshape(SF_BUCKETS, SF_PS, SF_L1).transpose(0, 2, 1).reshape(-1, SF_PS)
    psqt = t["psqt"].reshape(SF_BUCKETS, SF_PS, SF_PSQT_BUCKETS).transpose(0, 2, 1).reshape(-1, SF_PS)
    return {"ft_neurons": ft.astype(np.float64), "psqt": psqt.astype(np.float64)}


def textbook_material() -> np.ndarray:
    value = np.array([1, 3, 3, 5, 9, 0], dtype=np.float64)
    return np.concatenate([np.repeat(value, 64), -np.repeat(value, 64)])[None, :]


def correlations(vectors: np.ndarray, pub: dict[str, np.ndarray], rng: np.random.Generator) -> dict:
    out = {}
    null = permuted(vectors, rng)
    for target, matrix in pub.items():
        for centre in (False, True):
            key = f"{target}_{'plane_centred' if centre else 'raw'}"
            value, used = max_abs_corr(vectors, matrix, centre)
            null_value, _ = max_abs_corr(null, matrix, centre)
            out[key] = {"max_abs_r": round(value, 4), "vectors": used, "permutation_null_max_abs_r": round(null_value, 4)}
    return out


# ------------------------------------------------------------------ figure
def figure(nets: list[dict], path_png: Path, path_svg: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    hand_colour, trained_colour = "#2a78d6", "#eb6834"
    ink, ink2, surface = "#0b0b0b", "#52514e", "#fcfcfb"
    fig, axes = plt.subplots(2, 3, figsize=(14, 8), facecolor=surface)
    for ax, net in zip(axes.ravel(), nets):
        values = net["values"]
        nonzero = values[values != 0]
        low, high = np.percentile(nonzero, [0.1, 99.9])
        inside = nonzero[(nonzero >= low) & (nonzero <= high)]
        integer = bool(np.all(np.mod(inside, 1) == 0))
        bins = (np.arange(np.floor(low), np.ceil(high) + 2) - 0.5) if integer and high - low <= 400 else 200
        colour = hand_colour if net["kind"].startswith("hand") else trained_colour
        ax.hist(inside, bins=bins, color=colour, log=True, linewidth=0)
        ax.set_facecolor(surface)
        stats = net["stats"]
        ax.set_title(net["title"], fontsize=10.5, color=ink, loc="left", pad=34)
        ax.text(0.0, 1.02, f"{net['kind']}\n{stats['values']:,} values, {stats['zero_share']:.1%} exactly zero "
                f"(not drawn), {stats['distinct_values']:,} distinct", transform=ax.transAxes, ha="left",
                va="bottom", fontsize=8.5, color=ink2)
        ax.set_xlabel("weight value (stored units)", fontsize=9, color=ink2)
        ax.tick_params(colors=ink2, labelsize=8)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color("#c9c8c2")
        ax.grid(axis="y", color="#e6e5e0", linewidth=0.6)
        ax.set_axisbelow(True)
    for ax in axes[:, 0]:
        ax.set_ylabel("count (log scale)", fontsize=9, color=ink2)
    fig.suptitle("Weight-value histograms: hand-set nets (blue) vs gradient-trained nets (orange)",
                 fontsize=12.5, color=ink, x=0.01, ha="left")
    fig.text(0.01, 0.005, "Nonzero values between each net's 0.1st and 99.9th percentiles. "
             "Integer-valued nets use one bin per integer; others use 200 bins. "
             "Units differ between nets (each net's own stored units).",
             fontsize=8.5, color=ink2)
    fig.tight_layout(rect=(0, 0.02, 1, 0.95))
    fig.savefig(path_png, dpi=160, facecolor=surface)
    fig.savefig(path_svg, facecolor=surface)
    plt.close(fig)


# ------------------------------------------------------------------ main
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("public_net", type=Path, help="Stockfish 17.1 small .nnue file (not shipped)")
    args = parser.parse_args()
    if not (BUILD / "fable-net-O3/manifest.json").exists():
        sys.exit("run sh provenance/reproduce.sh first: it writes the start-up tensors to provenance/build/")

    raw = args.public_net.read_bytes()
    public_sha = hashlib.sha256(raw).hexdigest()
    name = args.public_net.name
    sf = read_stockfish_small(args.public_net)
    sf_values = np.concatenate([v.ravel().astype(np.float64) for k, v in sf.items() if not k.startswith("_")])
    sf_tensors = [k for k in sf if not k.startswith("_")]
    public = {"name": name, "sha256": public_sha, "url": PUBLIC_URL.format(name=name),
              "sha256_prefix_matches_name": name.startswith("nn-") and public_sha.startswith(name[3:15]),
              "source": "Stockfish 17.1, EvalFileDefaultNameSmall (src/evaluate.h at tag sf_17.1)",
              "description_in_file": str(sf["_description"]),
              "tensors_used": "all: feature-transformer biases (128) and weights (22528 x 128), PSQT weights "
                              "(22528 x 8), and all 8 layer stacks (fc_0 16x128, fc_1 32x30, fc_2 1x32, with biases; "
                              "zero padding columns dropped)",
              "tensor_count": len(sf_tensors)}

    loaders = [("Neon", "Neon (neon-open-0029)", "hand-set", neon),
               ("Astra", "Astra engine net (astra-open-0025)", "hand-set (formula + literals)", astra_engine),
               ("Fable", "Fable (fable-open-1005)", "hand-set", fable),
               ("Astra seed file", "Astra weights.npz (not read by the engine)", "hand-set (literal edits)", astra_seed),
               ("Control", "Control net, 768-16-8-1", "gradient-trained (Adam, Stockfish labels)", control)]
    rng = np.random.default_rng(NULL_SEED)
    pub_vectors = public_vectors(sf)
    public_set = public_dequantised(sf)
    sf_std = standardised_nonzero(sf_values)
    nets, report = [], {}
    for label, title, kind, loader in loaders:
        values, vectors, note = loader()
        stats = value_stats(values)
        entry = {"kind": kind, "what": note, **stats,
                 "ks_vs_public_standardised_nonzero": round(ks_statistic(standardised_nonzero(values), sf_std), 4),
                 "exact_equal_nonround_vs_public_dequantised": exact_equal_nonround(values, public_set),
                 "aligned_correlation_vs_public": correlations(vectors, pub_vectors, rng)}
        report[label] = entry
        nets.append({"title": title, "kind": kind, "values": values, "stats": stats})
        print(f"{label:16s} n={stats['values']:>9,} zero={stats['zero_share']:.3f} distinct={stats['distinct_values']:>7,} "
              f"top10={stats['top10_nonzero_share']:.3f} round={stats['round_share_of_nonzero']:.3f} "
              f"KS={entry['ks_vs_public_standardised_nonzero']}")
    sf_stats = value_stats(sf_values)
    report["Stockfish 17.1 small net"] = {"kind": "gradient-trained (public)", **sf_stats}
    nets.append({"title": f"Stockfish 17.1 small net ({name})", "kind": "gradient-trained (public)",
                 "values": sf_values, "stats": sf_stats})
    baselines = {"textbook material vector (1,3,3,5,9; opponent negated)":
                 correlations(textbook_material(), pub_vectors, rng),
                 "1000 Gaussian random 768-vectors (seed 0)":
                 correlations(np.random.default_rng(NULL_SEED).standard_normal((1000, 768)), pub_vectors, rng)}
    figure(nets, HERE / "fingerprint_hist.png", HERE / "fingerprint_hist.svg")
    definitions = {
        "zero_share": "share of values exactly 0",
        "distinct_values": "number of distinct values, including 0 if present",
        "top10_nonzero_share": "share of nonzero values equal to one of the net's 10 most frequent nonzero values",
        "round_share_of_nonzero": "share of nonzero values that are exact multiples of 1/8 in the net's stored "
                                  "units; integer-stored tensors are round by construction",
        "ks_vs_public_standardised_nonzero": "two-sample Kolmogorov-Smirnov statistic between the net's nonzero "
                                              "values and the public net's nonzero values, each standardised by its "
                                              "own mean and standard deviation",
        "exact_equal_nonround_vs_public_dequantised": "count and share of the net's non-round values that equal, "
                                                       "as float32, any public-net value divided by its nominal "
                                                       "Stockfish quantisation scale " + json.dumps(SF_SCALE) + ". "
                                                       "Two definitions of non-round: not a multiple of 1/8, and not "
                                                       "a multiple of 1/1024 (excludes short binary fractions such as "
                                                       "1/16, which the k/16 and k/64 grids contain trivially)",
        "aligned_correlation_vs_public": (
            "every 768-input weight vector of the net (first-layer units and piece-square tables) is mapped "
            "onto Stockfish's 11 x 64 HalfKAv2_hm piece-square planes (own/opponent pieces; both kings onto "
            "the king plane), in 4 orientations (identity, file mirror, rank flip with colours swapped, both). "
            "Max |Pearson r| is taken over all those vectors against every feature-transformer neuron of every "
            "king bucket (32 x 128 = 4096 vectors of 704) and every PSQT column (32 x 8 = 256). 'raw' uses the "
            "vectors as they are; 'plane_centred' first subtracts each 64-square plane's mean, which removes "
            "pure material (piece value) content and leaves square patterns. 'permutation_null' is the same "
            "maximum after shuffling each of the net's vectors (seed 0): the level reached by chance with the "
            "same values."),
    }
    out = {"public_net": public, "definitions": definitions, "nets": report, "correlation_baselines": baselines}
    (HERE / "fingerprint.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: v["aligned_correlation_vs_public"] for k, v in report.items()
                      if "aligned_correlation_vs_public" in v}, indent=1))
    print(json.dumps(baselines, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
