import chess
import pytest

from hwchess import search
from hwchess.net import Net, zero_weights
from hwchess.players import PolicyPlayer, SearchPlayer
from tests.test_net import random_weights
from hwchess.anchors import material_weights

TACTICAL_FENS = [
    "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5Q2/PPPP1PPP/RNB1K1NR w KQkq - 0 1",
    "r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/2N2N2/PPPP1PPP/R1BQK2R w KQkq - 4 5",
    "rnbqkbnr/ppp2ppp/8/3pp3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 3",
    "4k3/P7/8/8/8/8/7p/4K3 w - - 0 1",
    "r3k2r/pp1n1ppp/2p1pn2/q7/1bPP4/2N1PN2/PP1B1PPP/R2QKB1R b KQkq - 0 8",
]


def reference_value(evaluate, board: chess.Board, depth: int, ply: int, quiescence_ply: int = 0) -> float:
    """The same search with no alpha-beta cut-offs."""
    if depth == 0:
        if board.is_check():
            moves = list(board.legal_moves)
            if not moves:
                return -(search.MATE_SCORE - ply)
            if quiescence_ply >= search.QUIESCENCE_MAX_PLY:
                return max(-search.EVAL_CLIP, min(search.EVAL_CLIP, evaluate(board)))
            best = float("-inf")
        else:
            best = max(-search.EVAL_CLIP, min(search.EVAL_CLIP, evaluate(board)))
            if quiescence_ply >= search.QUIESCENCE_MAX_PLY:
                return best
            moves = [move for move in board.legal_moves if board.is_capture(move) or move.promotion]
        for move in moves:
            board.push(move)
            best = max(best, -reference_value(evaluate, board, 0, ply + 1, quiescence_ply + 1))
            board.pop()
        return best
    moves = list(board.legal_moves)
    if not moves:
        return -(search.MATE_SCORE - ply) if board.is_check() else 0.0
    if board.halfmove_clock >= 100 or board.is_insufficient_material() or board.is_repetition(3):
        return 0.0
    best = float("-inf")
    for move in moves:
        board.push(move)
        best = max(best, -reference_value(evaluate, board, depth - 1, ply + 1))
        board.pop()
    return best


def test_uci_order_key_sorts_like_uci_strings() -> None:
    for fen in TACTICAL_FENS:
        moves = list(chess.Board(fen).legal_moves)
        assert sorted(moves, key=search.uci_order_key) == sorted(moves, key=lambda move: move.uci())


@pytest.mark.parametrize("fen", TACTICAL_FENS[:3])
def test_alpha_beta_equals_full_minimax(fen: str, monkeypatch: pytest.MonkeyPatch) -> None:
    # A short quiescence keeps the unpruned reference affordable.
    monkeypatch.setattr(search, "QUIESCENCE_MAX_PLY", 2)
    evaluate = Net(random_weights(7)).evaluate
    board = chess.Board(fen)
    _, score = search.Searcher(evaluate, depth=2).best_move(board)
    best = float("-inf")
    for move in board.legal_moves:
        board.push(move)
        best = max(best, -reference_value(evaluate, board, 1, 1))
        board.pop()
    assert score == pytest.approx(best, abs=1e-9)


def test_finds_mate_in_one_and_avoids_being_mated() -> None:
    material = Net(material_weights())
    mate_in_one = chess.Board("6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1")
    move, score = search.Searcher(material.evaluate, 2).best_move(mate_in_one)
    assert move == chess.Move.from_uci("a1a8") and score == search.MATE_SCORE - 1
    # Black to move must stop Qxf7 mate (scholar's mate pattern).
    threatened = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5Q2/PPPP1PPP/RNB1K1NR b KQkq - 0 1")
    move, score = search.Searcher(material.evaluate, 2).best_move(threatened)
    threatened.push(move)
    assert chess.Move.from_uci("f3f7") not in threatened.legal_moves or not _is_mate_after(threatened, "f3f7")


def _is_mate_after(board: chess.Board, uci: str) -> bool:
    board.push_uci(uci)
    mated = board.is_checkmate()
    board.pop()
    return mated


def test_material_search_takes_a_hanging_queen() -> None:
    board = chess.Board("rnb1kbnr/pppp1ppp/8/4p3/4P2q/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 1")
    assert SearchPlayer(Net(material_weights())).choose(board) == chess.Move.from_uci("f3h4")


def test_policy_player_is_one_step_greedy_with_uci_tie_break() -> None:
    board = chess.Board()
    assert PolicyPlayer(Net(zero_weights())).choose(board).uci() == "a2a3"
    hanging = chess.Board("rnb1kbnr/pppp1ppp/8/4p3/4P2q/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 1")
    assert PolicyPlayer(Net(material_weights())).choose(hanging) == chess.Move.from_uci("f3h4")


def test_search_is_deterministic() -> None:
    evaluate = Net(random_weights(3)).evaluate
    board = chess.Board(TACTICAL_FENS[1])
    assert search.Searcher(evaluate).best_move(board) == search.Searcher(evaluate).best_move(board)
