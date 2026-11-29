import chess
import numpy as np
import pytest

from hwchess import features, net
from hwchess.anchors import material_weights

POSITIONS = [
    chess.STARTING_FEN,
    "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3",
    "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 2 3",
    "8/5k2/8/8/3Q4/8/2K5/8 b - - 0 1",
]


def random_weights(seed: int, hidden_dims: tuple[int, ...] = net.V0_HIDDEN_DIMS) -> net.Weights:
    rng = np.random.default_rng(seed)
    return {name: rng.normal(0.0, 0.3, shape).astype(np.float32)
            for name, shape in net.shapes_for(hidden_dims).items()}


def test_parameter_count_matches_interface() -> None:
    assert net.NUM_PARAMETERS == 13_217


def test_start_position_features() -> None:
    active = features.active_features(chess.Board())
    assert len(active) == 32 and active == sorted(active)
    assert features.index(0, chess.E2) in active  # own pawn on e2
    assert features.index(6 + 5, chess.E8) in active  # opponent king on e8
    assert features.describe(features.index(1, chess.F3)) == "own_knight@f3"


def test_features_are_side_to_move_relative() -> None:
    board = chess.Board(POSITIONS[1])
    mirrored = board.mirror()  # colours and ranks swapped, side to move swapped
    assert features.active_features(board) == features.active_features(mirrored)


@pytest.mark.parametrize("fen", POSITIONS)
def test_forward_matches_dense_formula(fen: str) -> None:
    weights = random_weights(1)
    board = chess.Board(fen)
    x = np.zeros(features.NUM_FEATURES)
    x[features.active_features(board)] = 1.0
    w = {name: tensor.astype(np.float64) for name, tensor in weights.items()}
    h1 = np.clip(w["w1"] @ x + w["b1"], 0.0, 1.0)
    h2 = np.clip(w["w2"] @ h1 + w["b2"], 0.0, 1.0)
    expected = w["psqt"] @ x + w["w3"] @ h2 + w["b3"][0]
    assert net.forward(weights, board) == pytest.approx(expected, abs=1e-9)
    trace = net.forward_trace(weights, board)
    assert trace.eval == net.forward(weights, board)
    assert trace.psqt_term + trace.hidden_term + float(w["b3"][0]) == pytest.approx(trace.eval, abs=1e-12)
    assert np.allclose(trace.h1, h1) and np.allclose(trace.h2, h2)


def test_zero_and_material_nets() -> None:
    assert net.forward(net.zero_weights(), chess.Board()) == 0.0
    material = material_weights()
    assert net.forward(material, chess.Board()) == 0.0
    white_queen_up = chess.Board("rnb1kbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1")
    assert net.forward(material, white_queen_up) == 900.0
    white_queen_up.turn = chess.BLACK
    assert net.forward(material, white_queen_up) == -900.0


def test_save_load_round_trip_and_hash(tmp_path) -> None:
    weights = random_weights(2)
    path = str(tmp_path / "w.npz")
    net.save_weights(path, weights)
    loaded = net.load_weights(path)
    assert all(np.array_equal(loaded[name], weights[name]) for name in net.SHAPES)
    assert net.weights_sha256(loaded) == net.weights_sha256(weights)
    assert net.weights_sha256(weights) != net.weights_sha256(net.zero_weights())


def test_validation_rejects_bad_weights(tmp_path) -> None:
    wrong_shape = net.zero_weights()
    wrong_shape["w2"] = np.zeros((8, 15), dtype=np.float32)
    wrong_dtype = net.zero_weights()
    wrong_dtype["b1"] = wrong_dtype["b1"].astype(np.float64)
    not_finite = net.zero_weights()
    not_finite["psqt"][3] = np.nan
    too_large = net.zero_weights()
    too_large["w3"][0] = 2e6
    missing = net.zero_weights()
    del missing["b3"]
    for bad in (wrong_shape, wrong_dtype, not_finite, too_large, missing):
        with pytest.raises(net.WeightFormatError):
            net.validate(bad)
    path = str(tmp_path / "bad.npz")
    np.savez(path, spec=np.array("other-spec"), **net.zero_weights())
    with pytest.raises(net.WeightFormatError):
        net.load_weights(path)


@pytest.mark.parametrize("hidden_dims", [(5,), (64, 16), (12, 7, 3)])
def test_flexible_shapes_match_the_dense_formula_and_round_trip(hidden_dims, tmp_path) -> None:
    weights = random_weights(4, hidden_dims)
    board = chess.Board(POSITIONS[1])
    x = np.zeros(features.NUM_FEATURES)
    x[features.active_features(board)] = 1.0
    hidden = x
    for layer in range(1, len(hidden_dims) + 1):
        hidden = np.clip(weights[f"w{layer}"].astype(np.float64) @ hidden + weights[f"b{layer}"], 0.0, 1.0)
    last = len(hidden_dims) + 1
    expected = (weights["psqt"].astype(np.float64) @ x + weights[f"w{last}"].astype(np.float64) @ hidden
                + float(weights[f"b{last}"][0]))
    assert net.forward(weights, board) == pytest.approx(expected, abs=1e-9)
    trace = net.forward_trace(weights, board)
    assert [len(layer) for layer in trace.post] == list(hidden_dims)
    path = str(tmp_path / "v1.npz")
    net.save_weights(path, weights)
    with np.load(path) as archive:
        assert str(archive["spec"]) == net.SPEC_V1 and tuple(archive["hidden_dims"]) == hidden_dims
    loaded = net.load_weights(path)
    assert net.hidden_dims_of(loaded) == hidden_dims
    assert net.weights_sha256(loaded) == net.weights_sha256(weights)


def test_first_version_shape_keeps_its_file_layout_and_hash() -> None:
    assert net.shapes_for((16, 8)) == net.SHAPES and net.parameter_count((120, 32)) == 96_953
    zero = net.zero_weights()
    # Hash of the all-zero (16, 8) net under the first version of the spec; it must never change.
    assert net.weights_sha256(zero) == "f5674dd5db0abba50b4d958a1815da752d5e7745388922157695948be70cad44"


def test_shape_limits() -> None:
    for bad_dims in ((), (8, 8, 8, 8), (0,)):
        with pytest.raises(net.WeightFormatError):
            net.shapes_for(bad_dims)
    assert net.parameter_count((200, 100)) > net.MAX_PARAMETERS
    with pytest.raises(net.WeightFormatError):
        net.validate(net.zero_weights((200, 100)))
