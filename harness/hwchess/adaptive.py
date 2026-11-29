"""Adaptive Elo match: play a net against the reference rungs nearest to its current estimate."""

from __future__ import annotations

import json
import math
import os
import re
import statistics
import time
from dataclasses import asdict, dataclass

from hwchess import elo
from hwchess.match import (
    OPPONENT_NODES, MatchConfig, MatchSummary, anchor_label, load_pairing, lost_game_pgns, run_match,
)
from hwchess.search import SEARCH_DEPTH

STOCKFISH_RUNG_ELOS = (1320, *range(1400, 3200, 100), 3190)
# Rungs above Stockfish's strongest strength-limited level: Stockfish without strength limiting, on one thread,
# at fixed nodes per move or on the clock. Ratings are on the UCI_Elo label scale, from 40-game chain matches
# that start at sf:3190 (2026-11-28); the Maia-anchored fit places these rungs independently.
# Full-strength Stockfish rungs above sf:3190, on the ladder's label scale (anchored rating minus the ~110-point
# offset of the 18:04 PT refit). 20000 and 50000 nodes were added for the 3500 push.
TOP_RUNGS = (("sfskill:20@10000/t1", 3111.0), ("sfskill:20@20000/t1", 3272.0), ("sfskill:20@30000/t1", 3326.0),
             ("sfskill:20@50000/t1", 3386.0), ("sfskill:20@100000/t1", 3434.0), ("sfskill:20/t1", 3504.0))
RESULT_FILE = "adaptive.json"
RATING_CLOCK_SECONDS, RATING_INCREMENT_SECONDS = 10.0, 0.1  # Stockfish's clock in rating matches
_OUT_OF_RANGE_STEP = 400.0  # how far to move the estimate after a 0 or 100 percent score
_LOOP_RESAMPLES = 200


@dataclass(frozen=True)
class AdaptiveConfig:
    """One adaptive match.

    Rungs are the Stockfish UCI_Elo levels plus, when `ladder_path` points at a `ladder.json`
    written by tools/calibrate_ladder.py, every other calibrated player in it. `rungs`
    replaces that list with explicit (spec, rating) pairs.
    """

    weights_path: str
    arm: str
    openings: str
    out_dir: str
    min_games: int = 100
    batch_pairs: int = 10
    start_elo: float = 1320.0
    ladder_path: str = ""
    workers: int = 1
    depth: int = SEARCH_DEPTH
    opponent_nodes: int = OPPONENT_NODES
    first_pair: int = 0
    rungs: tuple[tuple[str, float], ...] = ()
    player: str = ""  # player spec replacing weights_path and arm, for example "open:<directory>"
    clock_seconds: float = 0.0
    increment_seconds: float = 0.0
    threads: int = 1
    backend: str = "local"


@dataclass(frozen=True)
class AdaptiveResult:
    player_id: str
    elo: float
    elo_ci95: tuple[float, float]
    games: int
    wins: int
    draws: int
    losses: int
    matches: list[dict]
    lost_pgns: list[str]
    out_dir: str
    player_failures: int = 0
    player_depth: float | None = None
    one_sided: bool = False  # the Elo is a bound: every game was won, or every game was lost


def reference_rungs(config: AdaptiveConfig) -> dict[str, float]:
    """Opponent spec -> rating for every rung this match may use."""
    if config.rungs:
        return dict(config.rungs)
    rungs = {f"sf:{level}": float(level) for level in STOCKFISH_RUNG_ELOS}
    rungs.update(TOP_RUNGS)
    if config.ladder_path:
        with open(config.ladder_path, encoding="utf-8") as handle:
            ladder = json.load(handle)
        for identity, rating in ladder["ratings"].items():
            if anchor_label(identity) is None and math.isfinite(rating["elo"]):
                rungs[identity] = float(rating["elo"])
    return rungs


def _estimate(groups: dict[float, list[float]], resamples: int) -> tuple[elo.EloEstimate, bool]:
    """Estimate and whether it is only a bound.

    A 0 or 100 percent total score has no finite estimate; the value returned is then one
    step beyond the weakest or strongest rung played, and the flag is True.
    """
    estimate = elo.combined_elo(groups, resamples=resamples)
    if math.isfinite(estimate.elo):
        return estimate, False
    edge = max(groups) + _OUT_OF_RANGE_STEP if estimate.elo > 0 else min(groups) - _OUT_OF_RANGE_STEP
    return elo.EloEstimate(edge, estimate.low, estimate.high, estimate.score, estimate.pairs), True


def run_adaptive(config: AdaptiveConfig) -> AdaptiveResult:
    """Play batches against the nearest rung until `min_games` are done. Reruns resume."""
    rungs = reference_rungs(config)
    pairs_played: dict[str, int] = {}
    summaries: dict[str, MatchSummary] = {}
    scores: dict[str, list[float]] = {}
    current = config.start_elo
    games = 0
    while games < config.min_games:
        opponent = min(rungs, key=lambda spec: (abs(rungs[spec] - current), rungs[spec]))
        pairs_played[opponent] = pairs_played.get(opponent, 0) + config.batch_pairs
        run_dir = os.path.join(config.out_dir, re.sub(r"[^A-Za-z0-9.]+", "-", f"vs-{opponent}"))
        summaries[opponent] = run_match(MatchConfig(
            weights_path=config.weights_path, arm=config.arm, opponent=opponent, openings=config.openings,
            pairs=pairs_played[opponent], first_pair=config.first_pair, out_dir=run_dir,
            workers=config.workers, depth=config.depth, opponent_nodes=config.opponent_nodes,
            event="hwchess-adaptive", player=config.player, clock_seconds=config.clock_seconds,
            increment_seconds=config.increment_seconds, threads=config.threads, backend=config.backend,
        ))
        scores[opponent] = load_pairing(run_dir)[2]
        games = sum(2 * len(values) for values in scores.values())
        current = _estimate({rungs[spec]: values for spec, values in scores.items()}, _LOOP_RESAMPLES)[0].elo

    final, one_sided = _estimate({rungs[spec]: values for spec, values in scores.items()}, elo.BOOTSTRAP_RESAMPLES)
    result = AdaptiveResult(
        player_id=next(iter(summaries.values())).player_id,
        elo=final.elo,
        elo_ci95=(final.low, final.high),
        games=games,
        wins=sum(summary.wins for summary in summaries.values()),
        draws=sum(summary.draws for summary in summaries.values()),
        losses=sum(summary.losses for summary in summaries.values()),
        matches=[
            {"opponent": summary.opponent_id, "rating": rungs[spec], "wins": summary.wins,
             "draws": summary.draws, "losses": summary.losses, "score": summary.score,
             "run_dir": os.path.dirname(summary.games_path)}
            for spec, summary in sorted(summaries.items(), key=lambda item: rungs[item[0]])
        ],
        lost_pgns=[pgn for summary in summaries.values()
                   for pgn in lost_game_pgns(os.path.dirname(summary.games_path))],
        out_dir=config.out_dir,
        one_sided=one_sided,
        player_failures=sum(summary.player_failures for summary in summaries.values()),
        player_depth=(statistics.median(depths) if (depths := [
            summary.player_depth for summary in summaries.values() if summary.player_depth is not None]) else None),
    )
    with open(os.path.join(config.out_dir, RESULT_FILE), "w", encoding="utf-8") as handle:
        json.dump({"config": asdict(config), "result": asdict(result)}, handle, indent=2)
    return result


def record_round(
    rounds_path: str, model: str, round_number: int, config: AdaptiveConfig, result: AdaptiveResult,
    book: str = "dev", track: str = "FIXED", details: dict | None = None,
) -> dict:
    """Append one rated round to the shared rounds file that the leaderboard reads.

    `book` is "dev" for the feedback match after a submission, "heldout" for an occasional
    check on unseen openings and "final" for the final confirmation. `track` is "FIXED" or
    "OPEN". `details` carries what the leaderboard shows next to the Elo, for example
    {"parameters": 13217, "search": "fixed depth 2", "depth": 2, "language": "", "threads": 1}.
    """
    row = {
        "model": model, "round": round_number, "arm": config.arm, "book": book, "track": track,
        "player_id": result.player_id, "elo": result.elo, "low": result.elo_ci95[0],
        "high": result.elo_ci95[1], "games": result.games, "wins": result.wins,
        "draws": result.draws, "losses": result.losses, "out_dir": result.out_dir,
        "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        # which opponents the Elo is anchored to: Stockfish on a clock, or at a fixed node count
        "scale": "clock" if config.clock_seconds or track == "OPEN" else "nodes", **(details or {}),
    }
    os.makedirs(os.path.dirname(os.path.abspath(rounds_path)), exist_ok=True)
    with open(rounds_path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(row) + "\n")
    return row


def read_rounds(rounds_path: str) -> list[dict]:
    if not os.path.exists(rounds_path):
        return []
    with open(rounds_path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def best_so_far(rounds_path: str, model: str, arm: str) -> dict | None:
    """The model's rated round with the highest finite Elo estimate, if any."""
    rows = [row for row in read_rounds(rounds_path)
            if row["model"] == model and row["arm"] == arm and row["book"] == "dev"
            and math.isfinite(row["elo"])]
    return max(rows, key=lambda row: row["elo"]) if rows else None


def evaluate_submission(
    weights_path: str, out_dir: str, *, arm: str = "B", previous_rating: float | None = None,
    min_games: int = 100, openings: str = "books/dev.epd", first_pair: int = 0, ladder_path: str = "",
    workers: int = 1, annotate_games: int = 0, batch_pairs: int = 10, backend: str = "local",
    clock_seconds: float = RATING_CLOCK_SECONDS, increment_seconds: float = RATING_INCREMENT_SECONDS,
) -> dict:
    """Rate one FIXED-track submission and return the feedback for its author.

    Plays an adaptive match on the dev book and returns a JSON-serializable dictionary:
    book, games, wins, draws, losses, estimate {elo, low, high}, matches, and
    lost_games [{id, pgn, analysis}]. The first `annotate_games` lost games carry engine
    commentary in `analysis`; the rest have analysis None. Infinite bounds become None.
    Stockfish plays on the 10+0.1 clock, like the OPEN track's opponents; the net itself is
    not debited. Clocked Stockfish needs quiet cores, so use `backend="modal"`. With
    `clock_seconds=0` Stockfish searches a fixed number of nodes instead (the older scale).
    """
    from hwchess.review import annotate_losses  # starts Stockfish only when asked to

    result = run_adaptive(AdaptiveConfig(
        weights_path=weights_path, arm=arm, openings=openings, out_dir=out_dir, min_games=min_games,
        start_elo=previous_rating if previous_rating is not None else 1320.0,
        ladder_path=ladder_path, workers=workers, first_pair=first_pair, batch_pairs=batch_pairs,
        backend=backend, clock_seconds=clock_seconds, increment_seconds=increment_seconds,
    ))
    analyses = annotate_losses(result.lost_pgns, max_games=annotate_games) if annotate_games else []

    def finite(value: float) -> float | None:
        return value if math.isfinite(value) else None

    return {
        "book": "dev" if os.path.basename(openings) == "dev.epd" else os.path.basename(openings),
        "player_id": result.player_id,
        "games": result.games, "wins": result.wins, "draws": result.draws, "losses": result.losses,
        "estimate": {"elo": finite(result.elo), "low": finite(result.elo_ci95[0]),
                     "high": finite(result.elo_ci95[1]), "one_sided": result.one_sided},
        "matches": [{key: value for key, value in match.items() if key != "run_dir"} for match in result.matches],
        "lost_games": [
            {"id": f"loss-{index + 1}", "pgn": pgn, "analysis": analyses[index] if index < len(analyses) else None}
            for index, pgn in enumerate(result.lost_pgns)
        ],
    }
