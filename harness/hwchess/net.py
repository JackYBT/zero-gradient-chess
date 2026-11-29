"""Locked network spec, weight file format and reference forward pass.

A net is a small MLP on the 768 piece-square inputs plus a direct linear piece-square term:

    h_k  = clip01(w_k @ h_{k-1} + b_k)   for k = 1..L, with h_0 = x
    eval = psqt @ x + w_{L+1} @ h_L + b_{L+1}[0]

It has 1 to 3 hidden layers of any positive widths and at most 100,000 parameters.
The first version of the spec fixed the hidden widths to (16, 8); that shape stays valid.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import chess
import numpy as np

from hwchess.features import NUM_FEATURES, active_features

SPEC_V0 = "hwchess-net-v0"  # hidden widths fixed to (16, 8)
SPEC_V1 = "hwchess-net-v1"  # hidden widths stored in the file
V0_HIDDEN_DIMS = (16, 8)
MAX_HIDDEN_LAYERS = 3
MAX_PARAMETERS = 100_000
MAX_ABS_WEIGHT = 1e6

Weights = dict[str, np.ndarray]


class WeightFormatError(ValueError):
    """The weights do not match the locked spec."""


def shapes_for(hidden_dims: tuple[int, ...]) -> dict[str, tuple[int, ...]]:
    """Tensor name -> shape, in canonical (hashing) order, for the given hidden widths."""
    dims = tuple(hidden_dims)
    if not 1 <= len(dims) <= MAX_HIDDEN_LAYERS:
        raise WeightFormatError(f"need 1 to {MAX_HIDDEN_LAYERS} hidden layers, got {len(dims)}")
    if any(not isinstance(width, (int, np.integer)) or width < 1 for width in dims):
        raise WeightFormatError(f"hidden widths must be positive integers, got {dims}")
    shapes: dict[str, tuple[int, ...]] = {"psqt": (NUM_FEATURES,)}
    previous = NUM_FEATURES
    for layer, width in enumerate(dims, start=1):
        shapes[f"w{layer}"] = (int(width), previous)
        shapes[f"b{layer}"] = (int(width),)
        previous = int(width)
    shapes[f"w{len(dims) + 1}"] = (previous,)
    shapes[f"b{len(dims) + 1}"] = (1,)
    return shapes


def parameter_count(hidden_dims: tuple[int, ...]) -> int:
    return sum(int(np.prod(shape)) for shape in shapes_for(hidden_dims).values())


# Names kept from the first version of the spec; they describe the (16, 8) shape.
SPEC = SPEC_V0
HIDDEN1, HIDDEN2 = V0_HIDDEN_DIMS
SHAPES = shapes_for(V0_HIDDEN_DIMS)
NUM_PARAMETERS = parameter_count(V0_HIDDEN_DIMS)


def hidden_dims_of(weights: Weights) -> tuple[int, ...]:
    """Hidden widths implied by the tensors present."""
    layers = sum(1 for name in weights if name.startswith("w")) - 1
    dims = []
    for layer in range(1, layers + 1):
        tensor = weights.get(f"w{layer}")
        if tensor is None or tensor.ndim != 2:
            raise WeightFormatError(f"w{layer} is missing or is not a matrix")
        dims.append(int(tensor.shape[0]))
    return tuple(dims)


def output_weight_name(weights: Weights) -> str:
    """Name of the last-hidden-layer-to-output tensor; zeroing it switches the hidden layers off."""
    return f"w{len(hidden_dims_of(weights)) + 1}"


def zero_weights(hidden_dims: tuple[int, ...] = V0_HIDDEN_DIMS) -> Weights:
    return {name: np.zeros(shape, dtype=np.float32) for name, shape in shapes_for(hidden_dims).items()}


def validate(weights: Weights) -> None:
    dims = hidden_dims_of(weights)
    shapes = shapes_for(dims)
    if parameter_count(dims) > MAX_PARAMETERS:
        raise WeightFormatError(f"{parameter_count(dims)} parameters exceed the cap of {MAX_PARAMETERS}")
    if set(weights) != set(shapes):
        raise WeightFormatError(f"tensor names {sorted(weights)} != {sorted(shapes)}")
    for name, shape in shapes.items():
        tensor = weights[name]
        if tensor.dtype != np.float32:
            raise WeightFormatError(f"{name}: dtype {tensor.dtype}, expected float32")
        if tensor.shape != shape:
            raise WeightFormatError(f"{name}: shape {tensor.shape}, expected {shape}")
        if not np.all(np.isfinite(tensor)):
            raise WeightFormatError(f"{name}: contains a non-finite value")
        if tensor.size and float(np.max(np.abs(tensor))) > MAX_ABS_WEIGHT:
            raise WeightFormatError(f"{name}: absolute value above {MAX_ABS_WEIGHT:g}")


def save_weights(path: str, weights: Weights) -> None:
    """Write the canonical file. The (16, 8) shape is written in the first-version layout."""
    validate(weights)
    dims = hidden_dims_of(weights)
    tensors = {name: weights[name] for name in shapes_for(dims)}
    with open(path, "wb") as handle:
        if dims == V0_HIDDEN_DIMS:
            np.savez(handle, spec=np.array(SPEC_V0), **tensors)
        else:
            np.savez(handle, spec=np.array(SPEC_V1), hidden_dims=np.array(dims, dtype=np.int32), **tensors)


def load_weights(path: str) -> Weights:
    with np.load(path, allow_pickle=False) as archive:
        names = set(archive.files)
        if "spec" not in names:
            raise WeightFormatError(f"{path}: no spec entry")
        spec = str(archive["spec"])
        if spec not in (SPEC_V0, SPEC_V1):
            raise WeightFormatError(f"{path}: unknown spec {spec!r}")
        weights = {name: archive[name] for name in names - {"spec", "hidden_dims"}}
        stored_dims = tuple(int(width) for width in archive["hidden_dims"]) if "hidden_dims" in names else None
    validate(weights)
    dims = hidden_dims_of(weights)
    if spec == SPEC_V0 and (dims != V0_HIDDEN_DIMS or stored_dims is not None):
        raise WeightFormatError(f"{path}: {SPEC_V0} requires hidden widths {V0_HIDDEN_DIMS} and no hidden_dims")
    if spec == SPEC_V1 and stored_dims != dims:
        raise WeightFormatError(f"{path}: hidden_dims {stored_dims} do not match the tensors {dims}")
    return weights


def weights_sha256(weights: Weights) -> str:
    """Identity of a net. The (16, 8) shape hashes exactly as in the first version of the spec."""
    dims = hidden_dims_of(weights)
    if dims == V0_HIDDEN_DIMS:
        digest = hashlib.sha256(SPEC_V0.encode())
    else:
        digest = hashlib.sha256(SPEC_V1.encode())
        digest.update(np.array(dims, dtype="<i4").tobytes())
    for name in shapes_for(dims):
        digest.update(np.ascontiguousarray(weights[name], dtype="<f4").tobytes())
    return digest.hexdigest()


@dataclass(frozen=True)
class Trace:
    """Every intermediate value of one forward pass."""

    active: list[int]
    pre: list[np.ndarray]  # hidden layers before the clip, first layer first
    post: list[np.ndarray]  # hidden layers after the clip
    psqt_term: float
    hidden_term: float
    eval: float

    def _layer(self, values: list[np.ndarray], layer: int) -> np.ndarray:
        return values[layer] if layer < len(values) else np.zeros(0)

    @property
    def h1_pre(self) -> np.ndarray:
        return self._layer(self.pre, 0)

    @property
    def h1(self) -> np.ndarray:
        return self._layer(self.post, 0)

    @property
    def h2_pre(self) -> np.ndarray:
        return self._layer(self.pre, 1)

    @property
    def h2(self) -> np.ndarray:
        return self._layer(self.post, 1)


class Net:
    """Weights prepared for repeated evaluation. The arithmetic is the locked reference."""

    def __init__(self, weights: Weights) -> None:
        validate(weights)
        self.hidden_dims = hidden_dims_of(weights)
        self.sha256 = weights_sha256(weights)
        layers = len(self.hidden_dims)
        self._psqt: list[float] = weights["psqt"].astype(np.float64).tolist()
        self._w1_columns = np.ascontiguousarray(weights["w1"].T, dtype=np.float64)
        self._b1 = weights["b1"].astype(np.float64)
        self._upper = [
            (weights[f"w{layer}"].astype(np.float64), weights[f"b{layer}"].astype(np.float64))
            for layer in range(2, layers + 1)
        ]
        self._w_out = weights[f"w{layers + 1}"].astype(np.float64)
        self._b_out = float(weights[f"b{layers + 1}"][0])
        # With zero output weights the hidden term is exactly 0, so the hidden layers can be skipped.
        self._hidden_used = bool(np.any(self._w_out))

    def _psqt_term(self, active: list[int]) -> float:
        total = 0.0
        psqt = self._psqt
        for feature in active:
            total += psqt[feature]
        return total

    def _hidden(self, active: list[int]) -> tuple[list[np.ndarray], list[np.ndarray]]:
        pre = self._b1.copy()
        for row in self._w1_columns[active]:  # ascending feature order
            pre += row
        post = np.clip(pre, 0.0, 1.0)
        pres, posts = [pre], [post]
        for weight, bias in self._upper:
            pre = weight @ post + bias
            post = np.clip(pre, 0.0, 1.0)
            pres.append(pre)
            posts.append(post)
        return pres, posts

    def evaluate(self, board: chess.Board) -> float:
        """Evaluation for the side to move (centipawn convention)."""
        active = active_features(board)
        hidden_term = 0.0
        if self._hidden_used:
            hidden_term = float(self._w_out @ self._hidden(active)[1][-1])
        return self._psqt_term(active) + hidden_term + self._b_out

    def trace(self, board: chess.Board) -> Trace:
        active = active_features(board)
        pres, posts = self._hidden(active)
        psqt_term = self._psqt_term(active)
        hidden_term = float(self._w_out @ posts[-1])
        return Trace(active, pres, posts, psqt_term, hidden_term, psqt_term + hidden_term + self._b_out)


def forward(weights: Weights, board: chess.Board) -> float:
    return Net(weights).evaluate(board)


def forward_trace(weights: Weights, board: chess.Board) -> Trace:
    return Net(weights).trace(board)
