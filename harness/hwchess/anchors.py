"""Weak reference players below the lowest Stockfish level, for the bottom of the Elo ladder."""

from __future__ import annotations

import random

import chess
import chess.engine

from hwchess import features, net
from hwchess.search import uci_order_key

# Pawn, knight, bishop, rook, queen, king in centipawns.
MATERIAL_VALUES = (100.0, 320.0, 330.0, 500.0, 900.0, 0.0)


def material_weights() -> net.Weights:
    """The material-count-only evaluator: only `psqt` is non-zero."""
    weights = net.zero_weights()
    for piece, value in enumerate(MATERIAL_VALUES):
        for square in range(64):
            weights["psqt"][features.index(piece, square)] = value
            weights["psqt"][features.index(features.OPPONENT_CHANNEL_OFFSET + piece, square)] = -value
    return weights


def _sorted_legal_moves(board: chess.Board) -> list[chess.Move]:
    return sorted(board.legal_moves, key=uci_order_key)


class RandomPlayer:
    """Plays a uniformly random legal move."""

    external = False

    def __init__(self, name: str = "random") -> None:
        self.name = name
        self._rng = random.Random(0)

    def choose(self, board: chess.Board) -> chess.Move:
        return self._rng.choice(_sorted_legal_moves(board))

    def new_game(self, seed: str = "") -> None:
        self._rng = random.Random(seed)

    def close(self) -> None:
        pass


class GreedyMaterialPlayer:
    """Plays a move that leaves the best material balance one step ahead; ties at random."""

    external = False

    def __init__(self, name: str = "greedy") -> None:
        self.name = name
        self._net = net.Net(material_weights())
        self._rng = random.Random(0)

    def choose(self, board: chess.Board) -> chess.Move:
        best_moves: list[chess.Move] = []
        best_score = float("-inf")
        for move in _sorted_legal_moves(board):
            board.push(move)
            score = -self._net.evaluate(board)
            board.pop()
            if score > best_score:
                best_moves, best_score = [move], score
            elif score == best_score:
                best_moves.append(move)
        return self._rng.choice(best_moves)

    def new_game(self, seed: str = "") -> None:
        self._rng = random.Random(seed)

    def close(self) -> None:
        pass


class MixPlayer:
    """Plays a random legal move with a fixed probability, otherwise the inner player's move.

    Diluting a known player this way gives evenly spaced rungs between a random mover and
    the weakest Stockfish level.
    """

    def __init__(self, inner, random_fraction: float, name: str) -> None:
        if not 0.0 <= random_fraction <= 1.0:
            raise ValueError("random_fraction must be between 0 and 1")
        self._inner = inner
        self._random_fraction = random_fraction
        self.name = name
        self.external = inner.external
        self._rng = random.Random(0)

    def choose(self, board: chess.Board, limit: chess.engine.Limit | None = None) -> chess.Move:
        if self._rng.random() < self._random_fraction:
            return self._rng.choice(_sorted_legal_moves(board))
        if limit is not None and self.external:
            return self._inner.choose(board, limit)
        return self._inner.choose(board)

    def new_game(self, seed: str = "") -> None:
        self._rng = random.Random(seed)
        self._inner.new_game(seed)

    def close(self) -> None:
        self._inner.close()
