"""Locked fixed shallow search for Arm B. Identical for every net and every control."""

from __future__ import annotations

from typing import Callable

import chess

SEARCH_DEPTH = 2
QUIESCENCE_MAX_PLY = 8
MATE_SCORE = 100_000.0
EVAL_CLIP = 50_000.0
_INFINITY = float("inf")

# UCI promotion letters in alphabetical order: b, n, q, r.
_PROMOTION_UCI_RANK = {None: 0, chess.BISHOP: 1, chess.KNIGHT: 2, chess.QUEEN: 3, chess.ROOK: 4}
_SQUARE_UCI_RANK = [chess.square_file(square) * 8 + chess.square_rank(square) for square in chess.SQUARES]
_MAX_PRIORITY = 127

Evaluator = Callable[[chess.Board], float]


def uci_order_key(move: chess.Move) -> int:
    """Integer that sorts moves exactly like their UCI strings."""
    return (
        _SQUARE_UCI_RANK[move.from_square] * 512
        + _SQUARE_UCI_RANK[move.to_square] * 8
        + _PROMOTION_UCI_RANK[move.promotion]
    )


def _priority(board: chess.Board, move: chess.Move) -> int:
    """Most valuable victim, then least valuable attacker; promotions add their piece rank.

    Piece types rank pawn 1 to king 6. The ranks change speed and tie-breaks only,
    never the minimax value.
    """
    priority = 0
    if board.is_capture(move):
        victim = board.piece_type_at(move.to_square) or chess.PAWN  # en passant
        attacker = board.piece_type_at(move.from_square)
        priority = victim * 8 - attacker + 8
    if move.promotion:
        priority += move.promotion * 8
    return priority


def _ordered(board: chess.Board, moves: list[chess.Move]) -> list[chess.Move]:
    return sorted(moves, key=lambda move: (_MAX_PRIORITY - _priority(board, move)) * 262_144 + uci_order_key(move))


def _noisy_moves(board: chess.Board) -> list[chess.Move]:
    """Legal captures (including en passant) and all promotions."""
    moves = list(board.generate_legal_captures())
    promoting_pawns = board.pawns & board.occupied_co[board.turn] & (
        chess.BB_RANK_7 if board.turn == chess.WHITE else chess.BB_RANK_2
    )
    if promoting_pawns:
        last_rank = chess.BB_RANK_8 if board.turn == chess.WHITE else chess.BB_RANK_1
        moves.extend(board.generate_legal_moves(promoting_pawns, last_rank & ~board.occupied))
    return moves


class Searcher:
    """Fixed-depth negamax alpha-beta with capture quiescence."""

    def __init__(self, evaluate: Evaluator, depth: int = SEARCH_DEPTH) -> None:
        if depth < 1:
            raise ValueError("depth must be at least 1")
        self._evaluate = evaluate
        self.depth = depth
        self.nodes = 0

    def best_move(self, board: chess.Board) -> tuple[chess.Move, float]:
        """Best move and its score for the side to move. The board must have a legal move."""
        moves = _ordered(board, list(board.legal_moves))
        if not moves:
            raise ValueError("no legal move in this position")
        best_move = moves[0]
        best_score = -_INFINITY
        for move in moves:
            board.push(move)
            score = -self._negamax(board, self.depth - 1, -_INFINITY, -best_score, 1)
            board.pop()
            if score > best_score:
                best_score = score
                best_move = move
        return best_move, best_score

    def _leaf(self, board: chess.Board) -> float:
        return max(-EVAL_CLIP, min(EVAL_CLIP, self._evaluate(board)))

    def _negamax(self, board: chess.Board, depth: int, alpha: float, beta: float, ply: int) -> float:
        if depth == 0:
            return self._quiesce(board, alpha, beta, ply, 0)
        self.nodes += 1
        moves = list(board.legal_moves)
        if not moves:
            return -(MATE_SCORE - ply) if board.is_check() else 0.0
        if board.halfmove_clock >= 100 or board.is_insufficient_material() or board.is_repetition(3):
            return 0.0
        best = -_INFINITY
        for move in _ordered(board, moves):
            board.push(move)
            score = -self._negamax(board, depth - 1, -beta, -alpha, ply + 1)
            board.pop()
            if score > best:
                best = score
                if score > alpha:
                    alpha = score
                    if alpha >= beta:
                        break
        return best

    def _quiesce(self, board: chess.Board, alpha: float, beta: float, ply: int, quiescence_ply: int) -> float:
        self.nodes += 1
        if board.is_check():
            moves = list(board.legal_moves)
            if not moves:
                return -(MATE_SCORE - ply)
            if quiescence_ply >= QUIESCENCE_MAX_PLY:
                return self._leaf(board)
            best = -_INFINITY
        else:
            best = self._leaf(board)
            if quiescence_ply >= QUIESCENCE_MAX_PLY or best >= beta:
                return best
            alpha = max(alpha, best)
            moves = _noisy_moves(board)
        for move in _ordered(board, moves):
            board.push(move)
            score = -self._quiesce(board, -beta, -alpha, ply + 1, quiescence_ply + 1)
            board.pop()
            if score > best:
                best = score
                if score > alpha:
                    alpha = score
                    if alpha >= beta:
                        break
        return best
