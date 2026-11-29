"""Play neighbouring rungs of the reference ladder against each other and fit their ratings.

Usage:
  python -m tools.calibrate_ladder --rungs random greedy mix:0.5:sf:1320 sf:1320 sf:1500 \\
      --pairs 100 --workers 2 --out runs/ladder

Rungs are listed weakest first. Each rung plays the next `--span` rungs above it.
Stockfish UCI_Elo rungs keep their label unless --free-labels is given, in which case only
the lowest one is fixed and the measured spacing of the others is reported.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from dataclasses import asdict

from hwchess import elo
from hwchess.match import OPPONENT_NODES, MatchConfig, anchor_label, load_pairing, run_match

LADDER_FILE = "ladder.json"


def run_directory(out_dir: str, lower: str, upper: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9.]+", "-", f"{upper}__vs__{lower}")
    return os.path.join(out_dir, safe)


def fixed_ratings(identities: list[str], free_labels: bool) -> dict[str, float]:
    labelled = {name: label for name in identities if (label := anchor_label(name)) is not None}
    if not labelled:
        raise SystemExit("the ladder needs at least one Stockfish UCI_Elo rung as its anchor")
    if free_labels:
        lowest = min(labelled, key=labelled.get)
        return {lowest: labelled[lowest]}
    return labelled


def fit_ladder(run_dirs: list[str], free_labels: bool, resamples: int) -> dict:
    pairings = [load_pairing(run_dir) for run_dir in run_dirs]
    identities = sorted({name for a, b, _ in pairings for name in (a, b)})
    fixed = fixed_ratings(identities, free_labels)
    estimates = elo.bootstrap_ratings(pairings, fixed, resamples=resamples)
    return {
        "fixed": fixed,
        "ratings": {name: asdict(estimate) for name, estimate in sorted(estimates.items(), key=lambda kv: kv[1].elo)},
        "pairings": [{"player": a, "opponent": b, "pairs": len(scores),
                      "score": sum(scores) / len(scores) if scores else None} for a, b, scores in pairings],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rungs", nargs="+", required=True)
    parser.add_argument("--openings", default="books/eval.epd")
    parser.add_argument("--pairs", type=int, required=True)
    parser.add_argument("--first-pair", type=int, default=0)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--span", type=int, default=1)
    parser.add_argument("--nodes", type=int, default=OPPONENT_NODES)
    parser.add_argument("--out", required=True)
    parser.add_argument("--free-labels", action="store_true")
    parser.add_argument("--resamples", type=int, default=elo.BOOTSTRAP_RESAMPLES)
    args = parser.parse_args()

    run_dirs: list[str] = []
    for index, lower in enumerate(args.rungs):
        for upper in args.rungs[index + 1:index + 1 + args.span]:
            run_dir = run_directory(args.out, lower, upper)
            run_match(MatchConfig(
                weights_path="", arm="B", player=upper, opponent=lower, openings=args.openings,
                pairs=args.pairs, first_pair=args.first_pair, out_dir=run_dir, workers=args.workers,
                opponent_nodes=args.nodes, event="hwchess-ladder",
            ))
            run_dirs.append(run_dir)
    ladder = fit_ladder(run_dirs, args.free_labels, args.resamples)
    with open(os.path.join(args.out, LADDER_FILE), "w", encoding="utf-8") as handle:
        json.dump(ladder, handle, indent=2)
    print(json.dumps(ladder, indent=2))


if __name__ == "__main__":
    main()
