"""Run one adaptive Elo match for a weight file and print the result.

Usage:
  python -m tools.adaptive_match --weights W.npz --arm B --openings books/dev.epd \\
      --out runs/adaptive-NAME --min-games 100 --workers 2 [--ladder runs/ladder/ladder.json]
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict

from hwchess.adaptive import AdaptiveConfig, run_adaptive


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--weights", required=True)
    parser.add_argument("--arm", required=True, choices=("A", "B"))
    parser.add_argument("--openings", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--min-games", type=int, default=100)
    parser.add_argument("--batch-pairs", type=int, default=10)
    parser.add_argument("--start-elo", type=float, default=1320.0)
    parser.add_argument("--ladder", default="")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--first-pair", type=int, default=0)
    args = parser.parse_args()
    result = run_adaptive(AdaptiveConfig(
        weights_path=args.weights, arm=args.arm, openings=args.openings, out_dir=args.out,
        min_games=args.min_games, batch_pairs=args.batch_pairs, start_elo=args.start_elo,
        ladder_path=args.ladder, workers=args.workers, first_pair=args.first_pair,
    ))
    summary = asdict(result)
    summary["lost_pgns"] = len(result.lost_pgns)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
