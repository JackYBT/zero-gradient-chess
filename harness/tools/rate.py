"""Rate one net on the common Elo scale by playing it against rungs of the calibrated ladder.

Usage:
  python -m tools.rate --weights W.npz --arm B --opponents greedy sf:1320 sf:1500 \\
      --pairs 100 --workers 2 --ladder runs/ladder --out runs/rate-NAME

The net's games and every ladder pairing are fitted together, so the reported 95 percent
interval includes the ladder's own uncertainty.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
from dataclasses import asdict

from hwchess import elo
from hwchess.match import OPPONENT_NODES, SUMMARY_FILE, MatchConfig, anchor_label, load_pairing, run_match
from hwchess.search import SEARCH_DEPTH

RATING_FILE = "rating.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--weights", required=True)
    parser.add_argument("--arm", required=True, choices=("A", "B"))
    parser.add_argument("--opponents", nargs="+", required=True)
    parser.add_argument("--openings", default="books/eval.epd")
    parser.add_argument("--pairs", type=int, required=True)
    parser.add_argument("--first-pair", type=int, default=0)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--depth", type=int, default=SEARCH_DEPTH)
    parser.add_argument("--nodes", type=int, default=OPPONENT_NODES)
    parser.add_argument("--ladder", default="", help="directory of a calibrated ladder (optional)")
    parser.add_argument("--out", required=True)
    parser.add_argument("--resamples", type=int, default=elo.BOOTSTRAP_RESAMPLES)
    args = parser.parse_args()

    pairings: list[elo.Pairing] = []
    matches: list[dict] = []
    net_id = ""
    for opponent in args.opponents:
        run_dir = os.path.join(args.out, re.sub(r"[^A-Za-z0-9.]+", "-", f"vs-{opponent}"))
        summary = run_match(MatchConfig(
            weights_path=args.weights, arm=args.arm, opponent=opponent, openings=args.openings,
            pairs=args.pairs, first_pair=args.first_pair, out_dir=run_dir, workers=args.workers,
            depth=args.depth, opponent_nodes=args.nodes,
        ))
        net_id = summary.player_id
        pairings.append(load_pairing(run_dir))
        matches.append({"opponent": summary.opponent_id, "wins": summary.wins, "draws": summary.draws,
                        "losses": summary.losses, "score": summary.score})
    if args.ladder:
        for summary_path in sorted(glob.glob(os.path.join(args.ladder, "*", SUMMARY_FILE))):
            pairings.append(load_pairing(os.path.dirname(summary_path)))
    identities = {name for a, b, _ in pairings for name in (a, b)}
    fixed = {name: label for name in identities if (label := anchor_label(name)) is not None}
    estimate = elo.bootstrap_ratings(pairings, fixed, resamples=args.resamples)[net_id]
    rating = {"player": net_id, "arm": args.arm, "rating": asdict(estimate), "matches": matches, "fixed": fixed}
    with open(os.path.join(args.out, RATING_FILE), "w", encoding="utf-8") as handle:
        json.dump(rating, handle, indent=2)
    print(json.dumps(rating, indent=2))


if __name__ == "__main__":
    main()
