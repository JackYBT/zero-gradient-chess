"""Fit every finished match under some directories on one Elo scale and print a table.

Usage:
  python -m tools.scoreboard --roots runs/ladder runs/rate-A runs/rate-B \\
      --label net:0123456789ab:B:d2="Model X, search" --out runs/scoreboard.json

Every directory below a root that holds a `summary.json` is one match. Stockfish UCI_Elo
players keep their label; everything else is fitted together, with 95 percent intervals from
resampling opening pairs.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
from dataclasses import asdict

from hwchess import elo
from hwchess.match import SUMMARY_FILE, anchor_label, load_pairing


def collect_pairings(roots: list[str]) -> list[elo.Pairing]:
    run_dirs = sorted({
        os.path.dirname(path)
        for root in roots
        for path in glob.glob(os.path.join(root, "**", SUMMARY_FILE), recursive=True)
    })
    pairings = [load_pairing(run_dir) for run_dir in run_dirs]
    return [pairing for pairing in pairings if pairing[2]]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--roots", nargs="+", required=True)
    parser.add_argument("--label", action="append", default=[], metavar="PLAYER_ID=NAME")
    parser.add_argument("--out", default="")
    parser.add_argument("--resamples", type=int, default=elo.BOOTSTRAP_RESAMPLES)
    args = parser.parse_args()

    labels = dict(item.split("=", 1) for item in args.label)
    pairings = collect_pairings(args.roots)
    identities = {name for a, b, _ in pairings for name in (a, b)}
    fixed = {name: label for name in identities if (label := anchor_label(name)) is not None}
    estimates = elo.bootstrap_ratings(pairings, fixed, resamples=args.resamples)
    rows = [
        {"player": name, "name": labels.get(name, name), "fixed": name in fixed, **asdict(estimate)}
        for name, estimate in sorted(estimates.items(), key=lambda item: -item[1].elo)
    ]
    print("| Player | Elo | 95% interval | Opening pairs | Score |")
    print("|---|---:|---|---:|---:|")
    for row in rows:
        interval = "label (fixed)" if row["fixed"] else f"{row['low']:.0f} to {row['high']:.0f}"
        print(f"| {row['name']} | {row['elo']:.0f} | {interval} | {row['pairs']} | {row['score']:.3f} |")
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            json.dump({"rows": rows, "pairings": [
                {"player": a, "opponent": b, "pairs": len(scores), "score": sum(scores) / len(scores)}
                for a, b, scores in pairings]}, handle, indent=2)


if __name__ == "__main__":
    main()
