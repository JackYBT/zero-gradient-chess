"""Engine commentary on lost games, for an author to study as a human player would."""

from __future__ import annotations

import io

import chess
import chess.engine
import chess.pgn

from hwchess.match import STOCKFISH_COMMAND

REVIEW_NODES = 10_000
MAX_NOTED_MISTAKES = 5
MISTAKE_CENTIPAWNS = 100
_MATE_CENTIPAWNS = 10_000
_MATE_DISPLAY_THRESHOLD = 9_000


def _describe(centipawns: int) -> str:
    """Evaluation in pawns, or a forced mate in words."""
    if centipawns >= _MATE_DISPLAY_THRESHOLD:
        return "forced mate for"
    if centipawns <= -_MATE_DISPLAY_THRESHOLD:
        return "forced mate against"
    return f"{centipawns / 100:+.1f} for"


def _loser(game: chess.pgn.Game) -> chess.Color | None:
    return {"1-0": chess.BLACK, "0-1": chess.WHITE}.get(game.headers.get("Result", ""))


def annotate_loss(pgn_text: str, engine: chess.engine.SimpleEngine, nodes: int = REVIEW_NODES) -> str:
    """Return the PGN with full-strength engine comments on the loser's biggest mistakes.

    Every position is analysed once. A move's cost is the drop in the loser's evaluation
    from before the move to after it. The costliest moves get a comment with both
    evaluations (in pawns, positive is good for the loser) and the move the engine preferred.
    """
    game = chess.pgn.read_game(io.StringIO(pgn_text))
    if game is None:
        raise ValueError("no game in the PGN text")
    loser = _loser(game)
    if loser is None:
        return pgn_text
    limit = chess.engine.Limit(nodes=nodes)
    nodes_in_game = list(game.mainline())
    board = game.board()
    evaluations: list[int] = []  # loser's point of view, one per position
    preferred: list[chess.Move | None] = []
    for node in [None, *nodes_in_game]:
        if node is not None:
            board.push(node.move)
        if board.is_game_over():
            evaluations.append(-_MATE_CENTIPAWNS if board.is_checkmate() and board.turn == loser else 0)
            preferred.append(None)
            continue
        info = engine.analyse(board, limit)
        evaluations.append(info["score"].pov(loser).score(mate_score=_MATE_CENTIPAWNS))
        preferred.append(info["pv"][0] if info.get("pv") else None)

    mistakes = []
    replay = game.board()
    for index, node in enumerate(nodes_in_game):
        if replay.turn == loser:
            cost = evaluations[index] - evaluations[index + 1]
            if cost >= MISTAKE_CENTIPAWNS:
                better = replay.san(preferred[index]) if preferred[index] else "?"
                mistakes.append((cost, node, evaluations[index], evaluations[index + 1], better))
        replay.push(node.move)
    for cost, node, before, after, better in sorted(mistakes, key=lambda item: -item[0])[:MAX_NOTED_MISTAKES]:
        node.comment = (f"mistake: evaluation {_describe(before)} -> {_describe(after)} the losing side; "
                        f"engine preferred {better}")
    return str(game) + "\n\n"


def annotate_losses(pgn_texts: list[str], max_games: int = 5, nodes: int = REVIEW_NODES) -> list[str]:
    """Annotate up to `max_games` lost games with one full-strength Stockfish process."""
    engine = chess.engine.SimpleEngine.popen_uci(STOCKFISH_COMMAND)
    try:
        engine.configure({"Threads": 1, "Hash": 16})
        return [annotate_loss(pgn_text, engine, nodes) for pgn_text in pgn_texts[:max_games]]
    finally:
        engine.quit()


def analyse_fens(fens: list[str], nodes: int) -> list[dict]:
    """Full-strength Stockfish evaluation and best line for each position, from the side to move.

    Results only: one Stockfish process, one thread, a fixed node budget. Used by the author self-test tool
    locally and on Modal.
    """
    engine = chess.engine.SimpleEngine.popen_uci(STOCKFISH_COMMAND)
    out = []
    try:
        engine.configure({"Threads": 1, "Hash": 64})
        for fen in fens:
            board = chess.Board(fen)
            info = engine.analyse(board, chess.engine.Limit(nodes=nodes))
            score = info["score"].pov(board.turn)
            line, probe = [], board.copy()
            for move in info.get("pv", [])[:12]:
                line.append(probe.san(move))
                probe.push(move)
            out.append({"eval_centipawns": score.score(), "mate_in": score.mate(), "best_line": line,
                        "depth": info.get("depth"), "nodes": info.get("nodes")})
    finally:
        engine.quit()
    return out
