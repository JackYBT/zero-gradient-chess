"""Locked input encoding: 768 binary piece-square features seen from the side to move."""

from __future__ import annotations

import chess

NUM_FEATURES = 768
NUM_CHANNELS = 12
OPPONENT_CHANNEL_OFFSET = 6
PIECE_NAMES = ("pawn", "knight", "bishop", "rook", "queen", "king")
_MIRROR_VERTICAL = 56


def index(channel: int, square: int) -> int:
    """Feature index for a channel (0-11) and a square (0-63, side-to-move frame)."""
    if not 0 <= channel < NUM_CHANNELS or not 0 <= square < 64:
        raise ValueError(f"channel {channel} or square {square} out of range")
    return channel * 64 + square


def active_features(board: chess.Board) -> list[int]:
    """Sorted indices of the features that are 1 for this position (at most 32)."""
    turn = board.turn
    flip = 0 if turn == chess.WHITE else _MIRROR_VERTICAL
    piece_sets = (board.pawns, board.knights, board.bishops, board.rooks, board.queens, board.kings)
    active: list[int] = []
    base = 0
    for occupied in (board.occupied_co[turn], board.occupied_co[not turn]):
        for piece_set in piece_sets:
            remaining = piece_set & occupied
            while remaining:  # inline bit scan; this is the hot loop of every search
                lowest = remaining & -remaining
                active.append(base + ((lowest.bit_length() - 1) ^ flip))
                remaining ^= lowest
            base += 64
    active.sort()
    return active


def describe(feature: int) -> str:
    """Human-readable name such as 'own_knight@f3' (square in the side-to-move frame)."""
    if not 0 <= feature < NUM_FEATURES:
        raise ValueError(f"feature {feature} out of range")
    channel, square = divmod(feature, 64)
    side = "own" if channel < OPPONENT_CHANNEL_OFFSET else "opp"
    piece = PIECE_NAMES[channel % OPPONENT_CHANNEL_OFFSET]
    return f"{side}_{piece}@{chess.square_name(square)}"
