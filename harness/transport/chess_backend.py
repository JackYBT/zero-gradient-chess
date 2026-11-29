"""Thin adapter to the shared, locked hwchess environment."""
from __future__ import annotations

from dataclasses import asdict, is_dataclass
import fcntl
from functools import wraps
import json
import math
import os
from pathlib import Path
import tempfile
from typing import Any, Mapping

import chess
import numpy as np


def numerical_slot(function: Any) -> Any:
    """Concurrent subscription authors share one host numerical slot."""
    @wraps(function)
    def wrapped(self: Any, *args: Any, **kwargs: Any) -> Any:
        path = Path(os.environ.get('CHESS_COMPUTE_LOCK',
                    str(Path(tempfile.gettempdir()) / 'handwritten-chess-numerical.lock')))
        with path.open('a') as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            return function(self, *args, **kwargs)
    return wrapped


class ChessBackend:
    canary_fen = chess.STARTING_FEN
    canary_tensor = 'b3'

    def __init__(self, directory: Path | None = None, *, arm: str = 'A') -> None:
        from hwchess import net
        self.net = net
        self.directory = directory
        self.arm = arm
        self._dev_sequence = 0
        self._book = Path(net.__file__).resolve().parents[1] / 'books' / 'dev.epd'
        self._openings = [line for line in self._book.read_text().splitlines()
                          if line.strip() and not line.lstrip().startswith('#')] if self._book.exists() else []
        self.dev_ids = tuple(f'dev{index:04d}' for index in range(len(self._openings)))
        self.specification = {
            'spec': net.SPEC, 'parameters': net.NUM_PARAMETERS,
            'features': '768 binary piece-square inputs. Index is channel*64+square. '
            'Channels 0..5 are own pawn, knight, bishop, rook, queen, king. '
            'Channels 6..11 are opponent pieces in the same order. '
            'Square a1=0, b1=1, h8=63. For Black to move, square is mirrored with square^56.',
            'forward': 'h1=clip(w1@x+b1,0,1); h2=clip(w2@h1+b2,0,1); '
            'value=psqt@x+w3@h2+b3[0]. Forward arithmetic uses float64 with ascending active columns.',
            'units': 'Centipawns from the side-to-move perspective.',
            'arm': arm, 'policy': 'Arm A scores each legal move by the negative value of its successor. '
            'Ties use ascending UCI order. Arm B uses the shared fixed shallow search.',
            'development_games': 'Each dev ID denotes one opening pair with seats swapped and costs two games.',
        }

    def zero_weights(self) -> dict[str, np.ndarray]:
        return self.net.zero_weights()

    @numerical_slot
    def inspect(self, fen: str, weights: Mapping[str, np.ndarray], top_k: int) -> dict[str, Any]:
        board = chess.Board(fen)
        trace = self.net.forward_trace(weights, board)
        scores = []
        for move in sorted(board.legal_moves, key=lambda m: m.uci()):
            successor = board.copy(stack=False)
            successor.push(move)
            scores.append({'uci': move.uci(), 'score': -float(self.net.forward(weights, successor))})
        scores.sort(key=lambda item: (-item['score'], item['uci']))
        layers = ({'layers_pre': [np.asarray(value).tolist() for value in trace.pre],
                   'layers': [np.asarray(value).tolist() for value in trace.post]}
                  if hasattr(trace, 'pre') else {})
        return {'fen': fen, 'value': float(trace.eval), 'active_features': list(trace.active), **layers,
                'h1_pre': np.asarray(trace.h1_pre).tolist(), 'h1': np.asarray(trace.h1).tolist(),
                'h2_pre': np.asarray(trace.h2_pre).tolist(), 'h2': np.asarray(trace.h2).tolist(),
                'psqt_term': float(trace.psqt_term), 'hidden_term': float(trace.hidden_term),
                'top_moves': scores[:top_k], 'bottom_moves': scores[-5:]}

    def evaluate(self, dev_ids: list[str], weights: Mapping[str, np.ndarray]) -> dict[str, Any]:
        from hwchess.match import MatchConfig, run_match
        from hwchess import modal_backend
        modal_backend.play_single_thread = modal_backend.play_multi_thread
        modal_backend.SINGLE_THREAD_CORES = 8
        if self.directory is None:
            raise ValueError('The host must supply a private development-game directory')
        self.directory.mkdir(parents=True, exist_ok=True)
        results = []
        for ident in dev_ids:
            if ident not in self.dev_ids:
                raise ValueError('Unknown fixed development opening')
            index = self.dev_ids.index(ident)
            root = self.directory / f'dev-call-{self._dev_sequence:04d}'
            self._dev_sequence += 1
            root.mkdir()
            opening = root / 'opening.epd'
            opening.write_text(self._openings[index] + '\n', encoding='utf-8')
            weight_path = root / 'draft.npz'
            self.net.save_weights(weight_path, weights)
            summary = run_match(MatchConfig(weights_path=str(weight_path), arm=self.arm,
                                opponent='sf:1320', openings=str(opening), pairs=1,
                                workers=1, out_dir=str(root / 'match'), backend='modal',
                                clock_seconds=10, increment_seconds=0.1))
            row = asdict(summary) if is_dataclass(summary) else dict(summary)
            def finite_stat(value: Any) -> Any:
                if isinstance(value, (tuple, list)):
                    return [finite_stat(item) for item in value]
                if isinstance(value, float) and not math.isfinite(value):
                    return 'negative_infinity' if value < 0 else 'positive_infinity'
                return value
            results.append({'dev_id': ident, **{name: row[name] for name in
                ('wins', 'draws', 'losses', 'score', 'elo_diff', 'elo_ci95') if name in row}})
            results[-1] = {key: finite_stat(value) for key, value in results[-1].items()}
        return {'opening_pairs': results, 'games': 2 * len(dev_ids)}

    def make_tools(self, directory: Path, *, limits: Any = None) -> Any:
        from .weights import WeightTools
        return WeightTools(self.zero_weights(), directory, specification=self.specification,
                           inspect=self.inspect, evaluate=self.evaluate, dev_ids=self.dev_ids,
                           games_per_id=2, limits=limits)


def create_backend() -> ChessBackend:
    return ChessBackend()
