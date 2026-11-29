"""Draw the paper's two figures from the leaderboard progress file.

Figure 1 (elo_over_time): every qualifying PURE NET development rating at 8 CPUs against the
Stockfish ladder, per model, with its 95% interval and the running best.
Figure 2 (best_with_ci): each model's best qualifying entry with its 95% interval; the small
dots are that model's other qualifying entries.

A row qualifies when the leaderboard lists it as PURE_NET, or when it was rated before its
audit landed (AWAITING_AUDIT) and the verdict snapshot records a PURE NET pass.

Usage (from paper/):
    python figures/make_figures.py                      # development numbers (draft)
    python figures/make_figures.py --final-since "2026-12-01 12:00:00"
        # Figure 2 uses the 400-game held-out confirmations played at or after that time (PT)

Inputs: data/progress.csv, data/pure-net-verdicts.json. Outputs: figures/*.pdf, *.png and *.svg.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
from dataclasses import dataclass

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PAPER = os.path.dirname(HERE)
PROGRESS = os.path.join(PAPER, "data", "progress.csv")
VERDICTS = os.path.join(PAPER, "data", "pure-net-verdicts.json")

# Fixed model order and colour (validated categorical slots 1-3; colour follows the model).
MODELS = (("fable", "Fable"), ("neon", "Neon"), ("astra", "Astra"))
COLOURS = {"fable": "#2a78d6", "neon": "#eb6834", "astra": "#1baf7a"}
INK, MUTED, GRID = "#0b0b0b", "#52514e", "#e4e3df"
SCALE = "sf_ladder"
CPUS = "8"
DEV_KIND, FINAL_KIND = "dev100", "confirmed400"
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


@dataclass(frozen=True)
class Rating:
    when: dt.datetime
    author: str
    entry: str
    elo: float
    low: float
    high: float
    games: int


def load_ratings(kind: str) -> list[Rating]:
    with open(VERDICTS, encoding="utf-8") as handle:
        verdicts = json.load(handle)["verdicts"]
    ratings = []
    with open(PROGRESS, encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            listed = row["list"] == "PURE_NET" or (
                row["list"] == "AWAITING_AUDIT" and verdicts.get(row["entry_id"]) == "PASS")
            if not (listed and row["kind"] == kind and row["cpus"] == CPUS and row["scale"] == SCALE):
                continue
            if not (row["elo"] and row["low"] and row["high"]):
                continue
            ratings.append(Rating(dt.datetime.strptime(row["time_pt"], TIME_FORMAT), row["author"],
                                  row["entry_id"], float(row["elo"]), float(row["low"]), float(row["high"]),
                                  int(row["games"])))
    return ratings


def one_per_entry(ratings: list[Rating]) -> list[Rating]:
    """Keep the rating with the most games for each entry (the latest one on a tie)."""
    best: dict[str, Rating] = {}
    for rating in ratings:
        kept = best.get(rating.entry)
        if kept is None or (rating.games, rating.when) > (kept.games, kept.when):
            best[rating.entry] = rating
    return sorted(best.values(), key=lambda r: r.when)


def style(axis) -> None:
    axis.grid(axis="y", color=GRID, linewidth=0.6)
    axis.set_axisbelow(True)
    for side in ("top", "right"):
        axis.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        axis.spines[side].set_color(MUTED)
        axis.spines[side].set_linewidth(0.6)
    axis.tick_params(colors=MUTED, labelsize=7, width=0.6)


def running_best(points: list[Rating]) -> tuple[list[dt.datetime], list[float]]:
    times, values, top = [], [], float("-inf")
    for rating in points:
        top = max(top, rating.elo)
        times.append(rating.when)
        values.append(top)
    return times, values


def elo_over_time(dev: list[Rating], out: str) -> None:
    points = one_per_entry(dev)
    lows = min(r.low for r in points)
    highs = max(r.high for r in points)
    figure, axes = plt.subplots(1, 3, figsize=(7.0, 2.35), sharey=True, constrained_layout=True)
    for axis, (author, name) in zip(axes, MODELS):
        style(axis)
        own = [r for r in points if r.author == author]
        colour = COLOURS[author]
        axis.vlines([r.when for r in own], [r.low for r in own], [r.high for r in own],
                    color=colour, alpha=0.25, linewidth=1.0)
        axis.scatter([r.when for r in own], [r.elo for r in own], s=9, color=colour,
                     edgecolors="white", linewidths=0.4, zorder=3)
        times, values = running_best(own)
        axis.step(times, values, where="post", color=colour, linewidth=1.6, zorder=4)
        if own:
            axis.annotate(f"{values[-1]:,.0f}", (times[-1], values[-1]), xytext=(3, 4),
                          textcoords="offset points", fontsize=7, color=INK)
        axis.set_title(f"{name} ({len(own)} entries)", fontsize=8, color=INK, loc="left")
        axis.xaxis.set_major_locator(mdates.HourLocator(byhour=(0, 12)))
        axis.xaxis.set_major_formatter(mdates.DateFormatter("%b %d\n%H:%M"))
    axes[0].set_ylim(lows - 40, highs + 60)
    axes[0].set_ylabel("Elo, Stockfish ladder (8 CPUs)", fontsize=7, color=MUTED)
    figure.supxlabel("time (PT)", fontsize=7, color=MUTED)
    save(figure, out)


def best_with_ci(dev: list[Rating], final: list[Rating] | None, out: str) -> None:
    points = one_per_entry(dev)
    headline = one_per_entry(final) if final is not None else points
    figure, axis = plt.subplots(figsize=(3.35, 1.9), constrained_layout=True)
    style(axis)
    axis.grid(axis="y", visible=False)
    axis.grid(axis="x", color=GRID, linewidth=0.6)
    labels = []
    for row, (author, name) in enumerate(reversed(MODELS)):
        colour = COLOURS[author]
        own = [r for r in points if r.author == author]
        axis.scatter([r.elo for r in own], [row] * len(own), s=7, color="#b9b8b2", zorder=2)
        candidates = [r for r in headline if r.author == author]
        if candidates:
            top = max(candidates, key=lambda r: r.elo)
            axis.hlines(row, top.low, top.high, color=colour, linewidth=2.0, zorder=3)
            axis.scatter([top.elo], [row], s=42, color=colour, edgecolors="white", linewidths=1.0, zorder=4)
            axis.annotate(f"{top.elo:,.0f}  [{top.low:,.0f}, {top.high:,.0f}]  n={top.games}",
                          (max([top.high] + [r.elo for r in own]), row), xytext=(5, -2.5),
                          textcoords="offset points", fontsize=6.5, color=INK)
        labels.append(name)
    axis.set_yticks(range(len(labels)), labels, fontsize=7.5, color=INK)
    axis.set_ylim(-0.6, len(labels) - 0.4)
    left = min(r.elo for r in points) - 60
    right = max([r.high for r in headline] + [r.elo for r in points]) + 330
    axis.set_xlim(left, right)
    what = "400-game held-out" if final is not None else "development"
    axis.set_xlabel(f"Elo, Stockfish ladder (8 CPUs), {what}", fontsize=7, color=MUTED)
    save(figure, out)


def save(figure, stem: str) -> None:
    for suffix in (".pdf", ".png", ".svg"):
        figure.savefig(stem + suffix, dpi=220)
    plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--final-since", help="PT time; use 400-game confirmations at or after it in figure 2")
    args = parser.parse_args()
    plt.rcParams.update({"font.family": "DejaVu Sans", "pdf.fonttype": 42, "svg.fonttype": "none",
                         "svg.hashsalt": "hwchess"})
    dev = load_ratings(DEV_KIND)
    final = None
    if args.final_since:
        since = dt.datetime.strptime(args.final_since, TIME_FORMAT)
        final = [r for r in load_ratings(FINAL_KIND) if r.when >= since]
        if not final:
            raise SystemExit(f"no {FINAL_KIND} PURE NET rows at or after {args.final_since}")
    elo_over_time(dev, os.path.join(HERE, "elo_over_time"))
    best_with_ci(dev, final, os.path.join(HERE, "best_with_ci"))
    for author, name in MODELS:
        own = one_per_entry([r for r in dev if r.author == author])
        top = max(own, key=lambda r: r.elo)
        print(f"{name}: {len(own)} qualifying entries; best {top.entry} {top.elo:.1f} "
              f"[{top.low:.1f}, {top.high:.1f}] n={top.games}")


if __name__ == "__main__":
    main()
