"""No-search play from an OPEN engine's own static evaluation.

For every legal move the harness sets up the child position and sends the engine's own "eval" command, which
prints the network's static score from the side to move in that child. The move whose child is worst for the
opponent is played. There is no quiescence and no lookahead. Mate and draws in the child are decided by the
rules, not by the engine. Ties go to the first move in UCI order.
"""
from __future__ import annotations

import subprocess

import chess
import chess.engine

EVAL_TIMEOUT_SECONDS = 30.0


class StaticEvalPlayer:
    external = True

    def __init__(self, command: list[str], name: str, cwd: str | None = None) -> None:
        self.name, self._command, self._cwd = name, command, cwd
        self.depths: list[int] = []
        self._proc: subprocess.Popen | None = None
        self._start()

    def _start(self) -> None:
        self._proc = subprocess.Popen(self._command, cwd=self._cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, text=True, bufsize=1)
        self._send("uci"); self._wait_for("uciok")
        self._send("isready"); self._wait_for("readyok")

    def _send(self, line: str) -> None:
        assert self._proc is not None and self._proc.stdin is not None
        self._proc.stdin.write(line + "\n"); self._proc.stdin.flush()

    def _wait_for(self, prefix: str) -> str:
        assert self._proc is not None and self._proc.stdout is not None
        while True:
            line = self._proc.stdout.readline()
            if not line:
                raise chess.engine.EngineTerminatedError(f"{self.name} exited")
            if line.startswith(prefix):
                return line.strip()

    def static_eval(self, board: chess.Board) -> int:
        """The engine's static score of `board`, from the side to move."""
        self._send(f"position fen {board.fen()}")
        self._send("eval")
        return int(float(self._wait_for("eval ").split()[1]))

    def choose(self, board: chess.Board, limit=None) -> chess.Move:
        best, best_score = None, None
        for move in sorted(board.legal_moves, key=lambda m: m.uci()):
            board.push(move)
            try:
                if board.is_checkmate():
                    score = 10 ** 9
                elif board.is_stalemate() or board.is_insufficient_material() or board.can_claim_draw():
                    score = 0
                else:
                    score = -self.static_eval(board)
            finally:
                board.pop()
            if best_score is None or score > best_score:
                best, best_score = move, score
        self.depths.append(0)
        return best

    def new_game(self, seed: str = "") -> None:
        self.depths = []
        self._send("ucinewgame"); self._send("isready"); self._wait_for("readyok")

    def close(self) -> None:
        if self._proc is not None:
            try:
                self._send("quit")
                self._proc.wait(timeout=5)
            except Exception:
                self._proc.kill()
            self._proc = None
