"""Head-to-head: a model's best hand-written player against the same model choosing its own moves.

The hand-written player (a net in Arm B or an OPEN-track engine) plays on a 10+0.1 clock.
The raw model picks each move itself and is exempt from the clock. The match is 20
seat-swapped games from the development book and is extended to 40 when the first 20 end
between 40 and 60 percent. If the model's transport is blocked, the match stops unscored at
that point and a later run with the same arguments resumes it.

    python -m tools.head_to_head --model <model> --player net:<weights.npz>:B \\
        --logs <private folder> --out <run folder> --results <head-to-head.json>
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import time
from dataclasses import replace

from hwchess import elo
from hwchess.match import GAMES_FILE, MatchConfig, _read_records, pair_scores, player_id, run_match

BASE_PAIRS = 10
EXTENDED_PAIRS = 20
EXTEND_LOW, EXTEND_HIGH = 0.4, 0.6
FIRST_PAIR = 150  # development openings that the round feedback does not rotate through


def run_head_to_head(config: MatchConfig) -> dict:
    """Play or resume the match and return its result row."""
    status, note = "complete", ""
    try:
        summary = run_match(config)
        if EXTEND_LOW <= summary.score <= EXTEND_HIGH:
            config = replace(config, pairs=EXTENDED_PAIRS)
            run_match(config)
    except RuntimeError as error:  # the model's transport is blocked: keep the finished games, score nothing new
        status, note = "stopped", f"{type(error).__name__}: {error}"[:300]
    return result_row(config, status, note)


def result_row(config: MatchConfig, status: str, note: str = "") -> dict:
    """The result row for the games recorded so far."""
    records = _read_records(os.path.join(config.out_dir, GAMES_FILE))
    scores = pair_scores(records)
    row = {
        "player_id": player_id(config.player_spec, config), "opponent_id": player_id(config.opponent, config),
        "status": status, "note": note, "games": len(records), "planned_games": 2 * config.pairs,
        "wins": sum(record["net_score"] == 1.0 for record in records),
        "draws": sum(record["net_score"] == 0.5 for record in records),
        "losses": sum(record["net_score"] == 0.0 for record in records),
        "raw_forfeits": sum(1 for record in records if record.get("failed_side")
                            and record["failed_side"] != ("white" if record["net_is_white"] else "black")),
        "time_control": f"{config.clock_seconds:g}+{config.increment_seconds:g} for the hand-written player",
        "book": "dev", "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    if scores:
        estimate = elo.elo_vs_anchor(scores)
        finite = lambda value: value if abs(value) != float("inf") else None  # noqa: E731
        row.update(score=estimate.score, pairs=estimate.pairs, elo_diff=finite(estimate.elo),
                   elo_diff_low=finite(estimate.low), elo_diff_high=finite(estimate.high))
    return row


def store_result(results_path: str, key: str, row: dict, keep_complete: bool = False) -> None:
    """Merge one row into the shared results file, under a lock. With `keep_complete`, a progress row never
    replaces a finished one (a progress report can land just after its match completed)."""
    os.makedirs(os.path.dirname(os.path.abspath(results_path)), exist_ok=True)
    with open(results_path, "a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.seek(0)
        text = handle.read()
        results = json.loads(text) if text.strip() else {}
        if keep_complete and results.get(key, {}).get("status") == "complete":
            return
        # one row per player and raw effort: drop rows of the same pair stored under an older key
        same = lambda old: (old.get("player_id") == row.get("player_id")  # noqa: E731
                            and old.get("raw_effort", "high") == row.get("raw_effort", "high"))
        results = {name: old for name, old in results.items() if name == key or not same(old)}
        results[key] = row
        handle.seek(0)
        handle.truncate()
        json.dump(results, handle, indent=2)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", required=True, help="the author model; its raw play is the opponent")
    parser.add_argument("--player", required=True, help="net:<weights>:B or open:<submission folder>")
    parser.add_argument("--track", default="FIXED", choices=("FIXED", "OPEN"))
    parser.add_argument("--logs", required=True, help="private folder for the raw model's requests and replies")
    parser.add_argument("--out", required=True)
    parser.add_argument("--results", default="", help="shared JSON file read by the leaderboard")
    parser.add_argument("--openings", default="books/dev.epd")
    parser.add_argument("--first-pair", type=int, default=FIRST_PAIR)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--round", type=int, default=0)
    parser.add_argument("--raw-effort", default="high", choices=("low", "medium", "high"),
                        help="reasoning effort of the raw model; match the effort of the published raw rating")
    parser.add_argument("--report", action="store_true",
                        help="play nothing: store the games finished so far as a running match")
    args = parser.parse_args()
    config = MatchConfig(
        weights_path="", arm="B", player=args.player, opponent=f"raw:{args.model}@{args.raw_effort}:{os.path.abspath(args.logs)}",
        openings=args.openings, pairs=BASE_PAIRS, out_dir=args.out, workers=args.workers,
        first_pair=args.first_pair, clock_seconds=10.0, increment_seconds=0.1, event=f"head-to-head {args.model}",
    )
    outcome = result_row(config, "running") if args.report else run_head_to_head(config)
    row = {"model": args.model, "track": args.track, "round": args.round, "raw_effort": args.raw_effort, **outcome}
    if args.results:
        entry = args.player.rstrip("/").rsplit("/", 1)[-1] if args.track == "OPEN" else ""
        key = f"{args.model}:{args.track}" + (f":{entry}" if entry else "")
        store_result(args.results, key + ("" if args.raw_effort == "high" else f"@{args.raw_effort}"), row,
                     keep_complete=args.report)
        if row.get("status") == "complete":  # the progress graph
            from tools import progress
            progress.append(os.path.join(os.path.dirname(os.path.abspath(args.results)), "progress.csv"),
                            progress.h2h_rows({key: row}))
    print(json.dumps(row, indent=2))


if __name__ == "__main__":
    from hwchess.process_lifetime import controller_process_group

    with controller_process_group():
        main()
