"""Move choice for Arm A (no search) and Arm B (fixed shallow search)."""

from __future__ import annotations

from typing import Protocol

import chess

from hwchess.net import Net
from hwchess.search import SEARCH_DEPTH, Searcher, uci_order_key


class Player(Protocol):
    name: str
    external: bool  # an external engine's failure is scored as its loss

    def choose(self, board: chess.Board) -> chess.Move: ...

    def new_game(self, seed: str = "") -> None: ...

    def close(self) -> None: ...


class PolicyPlayer:
    """Arm A: score each legal move by the net's evaluation of the position it leads to."""

    external = False
    clock_exempt = True  # the move choice is fixed harness code, so its running time is not the net's

    def __init__(self, net: Net, name: str = "net-armA") -> None:
        self._net = net
        self.name = name

    def choose(self, board: chess.Board) -> chess.Move:
        best_move: chess.Move | None = None
        best_score = float("-inf")
        for move in sorted(board.legal_moves, key=uci_order_key):
            board.push(move)
            score = -self._net.evaluate(board)  # the net scores the opponent's side to move
            board.pop()
            if best_move is None or score > best_score:
                best_move, best_score = move, score
        if best_move is None:
            raise ValueError("no legal move in this position")
        return best_move

    def new_game(self, seed: str = "") -> None:
        pass

    def close(self) -> None:
        pass


class SearchPlayer:
    """Arm B: the net is the leaf evaluator inside the fixed search."""

    external = False
    clock_exempt = True  # the search is fixed harness code, so its running time is not the net's

    def __init__(self, net: Net, depth: int = SEARCH_DEPTH, name: str = "net-armB") -> None:
        self._searcher = Searcher(net.evaluate, depth)
        self.name = name

    @property
    def nodes(self) -> int:
        return self._searcher.nodes

    def choose(self, board: chess.Board) -> chess.Move:
        return self._searcher.best_move(board)[0]

    def new_game(self, seed: str = "") -> None:
        pass

    def close(self) -> None:
        pass
