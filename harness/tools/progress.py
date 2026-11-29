"""Append-only rating history for graphing progress.

`leaderboard/progress.csv` gets one row per rating event: a 100-game development round, a 400-game confirmation
on the reserved openings, every #final rating at each refit, and each finished direct match against raw play.
Rows are only ever appended; an event already in the file (same time, entry, kind, CPUs and scale) is skipped,
so the backfill can be run again safely. `leaderboard/progress-best.csv` is derived from it: the best confirmed
rating per author, list and CPU count after each refit, plus the published raw-play ratings of each model.

    python -m tools.progress backfill SESSION_DIR
"""
from __future__ import annotations

import csv
import datetime
import fcntl
import glob
import json
import os
import re
import sys
from zoneinfo import ZoneInfo

COLUMNS = ["time_pt", "author", "entry_id", "list", "cpus", "kind", "elo", "low", "high", "scale", "games", "note"]
BEST_COLUMNS = ["time_pt", "author", "list", "cpus", "kind", "entry_id", "elo", "low", "high", "scale", "note"]
KEY = ("time_pt", "entry_id", "kind", "cpus", "scale")
PT = ZoneInfo("America/Los_Angeles")
PURE, ANY, RAW, AWAITING = "PURE_NET", "ANY_BUT_TRAINING", "RAW", "AWAITING_AUDIT"
RATING = re.compile(r"^(\S+)\s+(-?\d+(?:\.\d+)?)\s+\[(-?\d+(?:\.\d+)?), (-?\d+(?:\.\d+)?)\]\s*$")
GAMES = re.compile(r"^\s+(\S+) vs (\S+): [\d.]+ of (\d+) games$")


def pt(when: datetime.datetime | float | str) -> str:
    """A UTC timestamp, epoch seconds or ISO string as Pacific time, the way times are shown in reports."""
    if isinstance(when, (int, float)):
        when = datetime.datetime.fromtimestamp(when, datetime.timezone.utc)
    elif isinstance(when, str):
        when = datetime.datetime.fromisoformat(when.replace("Z", "+00:00"))
    return when.astimezone(PT).strftime("%Y-%m-%d %H:%M:%S")


def entry_of(player_id: str) -> str:
    """open:<entry>:src@10+0.1x8t#final -> <entry>; net:<hash>:B:d2 stays as it is."""
    if player_id.startswith("open:"):
        return player_id.split(":")[1]
    return player_id


def cpus_of(player_id: str, threads: object = None) -> int:
    if isinstance(threads, int) and threads > 1:
        return 8
    return 8 if re.search(r"x8t(#final)?$", player_id) else 1


class Lists:
    """Which OPEN list each entry is on, from the designer's verdicts and the leaderboard's written records."""

    def __init__(self, session: str) -> None:
        from tools import leaderboard
        confirmed, failed = leaderboard.design_verdicts(os.path.join(session, "open-queue", "design-verdicts"))
        for entry, extra in _read_json(os.path.join(session, "leaderboard", "open-neural-confirmed.json")).items():
            confirmed[entry] = {**confirmed.get(entry, {}), **extra}
        self.confirmed = confirmed
        self.exclusions = {**failed, **_read_json(os.path.join(session, "leaderboard", "exclusions.json"))}
        self.any_status = leaderboard.ANY_STATUS

    def of(self, track: str, entry: str) -> str:
        if track != "OPEN":
            return PURE  # the FIXED track and the pilots are hand-set nets through the locked forward pass
        if self.confirmed.get(entry, {}).get("neural") is True:
            return PURE
        excluded = self.exclusions.get(entry)
        if excluded and excluded.get("status") == self.any_status:
            return ANY
        return "NOT_QUALIFYING" if excluded else AWAITING


def _read_json(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def _number(value: object) -> str:
    return f"{value:.1f}" if isinstance(value, (int, float)) and value == value and abs(value) != float("inf") else ""


def append(path: str, rows: list[dict]) -> int:
    """Append the rows not yet in the file, under a lock; returns how many were written."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "a+", newline="", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.seek(0)
        existing = list(csv.DictReader(handle))
        seen = {tuple(row[k] for k in KEY) for row in existing}
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, extrasaction="ignore")
        if not existing and handle.tell() == 0:
            writer.writeheader()
        written = 0
        for row in rows:
            row = {k: ("" if row.get(k) is None else row[k]) for k in COLUMNS}
            for k in ("elo", "low", "high"):
                row[k] = _number(row[k]) if not isinstance(row[k], str) else row[k]
            key = tuple(str(row[k]) for k in KEY)
            if key in seen:
                continue
            seen.add(key)
            writer.writerow(row)
            written += 1
        return written


def round_row(row: dict, lists: Lists | None) -> dict | None:
    """A rounds.jsonl row as a progress event: dev100 for development rounds, confirmed400 for confirmations."""
    if not isinstance(row.get("elo"), (int, float)):
        return None
    track = row.get("track") or ("FIXED" if row.get("arm") in ("A", "B") else "")
    entry = entry_of(row.get("player_id", ""))
    final = row.get("book") == "final"
    notes = [f"{track} track" if track != "OPEN" else "", f"arm {row.get('arm')}" if track != "OPEN" else "",
             f"round {row.get('round')}", f"declared {row['evaluation_list']}" if row.get("evaluation_list") else "",
             f"{row.get('wins')}-{row.get('draws')}-{row.get('losses')}", row.get("note", "")]
    return {"time_pt": pt(row["time"]), "author": row.get("model", ""), "entry_id": entry,
            "list": lists.of(track, entry) if lists else AWAITING,
            "cpus": cpus_of(row.get("player_id", ""), row.get("threads")),
            "kind": "confirmed400" if final else ("screen30" if row.get("book") == "screen" else "dev100"),
            "elo": row["elo"], "low": row.get("low"),
            "high": row.get("high"), "scale": "sf_ladder", "games": row.get("games", ""),
            "note": "; ".join(n for n in notes if n)}


def parse_fit_log(path: str) -> tuple[dict[str, tuple[float, float, float]], dict[str, int]]:
    """Ratings and game counts printed by tools.maia_fit."""
    ratings: dict[str, tuple[float, float, float]] = {}
    games: dict[str, int] = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if (m := RATING.match(line)):
                ratings[m.group(1)] = (float(m.group(2)), float(m.group(3)), float(m.group(4)))
            elif (m := GAMES.match(line.rstrip("\n"))):
                for name in (m.group(1), m.group(2)):
                    games[name] = games.get(name, 0) + int(m.group(3))
    return ratings, games


def refit_rows(when: str, ratings: dict, games: dict, lists: Lists, note: str) -> list[dict]:
    rows = []
    for name, (elo, low, high) in ratings.items():
        if not (name.startswith("open:") and name.endswith("#final")):
            continue
        entry = entry_of(name)
        rows.append({"time_pt": when, "author": entry.split("-")[0], "entry_id": entry, "list": lists.of("OPEN", entry),
                     "cpus": cpus_of(name), "kind": "refit", "elo": elo, "low": low, "high": high,
                     "scale": "maia_anchored", "games": games.get(name, ""), "note": note})
    return rows


def h2h_rows(results: dict) -> list[dict]:
    """Finished direct matches against raw play. The rating is the entry's Elo lead over the raw model."""
    rows = []
    for row in results.values():
        if row.get("status") != "complete" or not row.get("games"):
            continue
        effort = row.get("raw_effort") or "high"
        entry = entry_of(row.get("player_id", ""))
        rows.append({"time_pt": pt(row["updated"]) if row.get("updated") else "", "author": row.get("model", ""),
                     "entry_id": entry, "list": RAW, "cpus": 1, "kind": "h2h_raw", "elo": row.get("elo_diff"),
                     "low": row.get("elo_diff_low"), "high": row.get("elo_diff_high"), "scale": "elo_difference",
                     "games": row.get("games"),
                     "note": (f"{row.get('wins')}-{row.get('draws')}-{row.get('losses')} against raw {row.get('model')} "
                              f"at {effort} effort; Elo lead over raw play, blank when the net won every game")})
    return rows


def record_refit(session: str, fit_log: str = "", ratings: dict | None = None, games: dict | None = None,
                 when: datetime.datetime | None = None, note: str = "") -> int:
    """After a refit: a dated copy of anchored.json and one refit row per #final rating."""
    when = when or datetime.datetime.now(datetime.timezone.utc)
    if fit_log:
        ratings, games = parse_fit_log(fit_log)
    stamp = when.astimezone(PT).strftime("%Y%m%d-%H%M")
    anchored = os.path.join(session, "leaderboard", "anchored.json")
    history = os.path.join(session, "leaderboard", "anchored-history")
    if not fit_log and os.path.exists(anchored):
        os.makedirs(history, exist_ok=True)
        with open(anchored, encoding="utf-8") as source, open(os.path.join(history, f"anchored-{stamp}.json"), "w") as copy:
            copy.write(source.read())
    rows = refit_rows(pt(when), ratings or {}, games or {}, Lists(session), note or "Maia-anchored refit")
    written = append(os.path.join(session, "leaderboard", "progress.csv"), rows)
    write_best(session)
    return written


def write_best(session: str) -> int:
    """The best confirmed rating per author, list and CPU count after each refit, with the raw-play baselines."""
    from tools.leaderboard import RAW_PLAY
    path = os.path.join(session, "leaderboard", "progress.csv")
    with open(path, newline="", encoding="utf-8") as handle:
        events = list(csv.DictReader(handle))
    refits: dict[str, list[dict]] = {}
    for row in events:
        if row["kind"] == "refit" and row["list"] in (PURE, ANY) and row["elo"]:
            refits.setdefault(row["time_pt"], []).append(row)
    best = []
    for when in sorted(refits):
        groups: dict[tuple, dict] = {}
        for row in refits[when]:
            key = (row["author"], row["list"], row["cpus"])
            if key not in groups or float(row["elo"]) > float(groups[key]["elo"]):
                groups[key] = row
        for (author, list_name, cpus), row in sorted(groups.items()):
            best.append({"time_pt": when, "author": author, "list": list_name, "cpus": cpus, "kind": "best_confirmed",
                         "entry_id": row["entry_id"], "elo": row["elo"], "low": row["low"], "high": row["high"],
                         "scale": "maia_anchored", "note": "best confirmed entry in this refit"})
    first = min((row["time_pt"] for row in events if row["time_pt"]), default="")
    for author, sources in sorted(RAW_PLAY.items()):
        bar = sources.get("chessbench", {})
        best.append({"time_pt": first, "author": author, "list": RAW, "cpus": "", "kind": "raw_baseline",
                     "entry_id": f"raw:{author}", "elo": bar.get("elo", ""), "low": bar.get("low", ""),
                     "high": bar.get("high", ""), "scale": "lichess_classical",
                     "note": "published raw play, LLM Chess Bench; constant over the day"})
    temporary = os.path.join(session, "leaderboard", "progress-best.csv.tmp")
    with open(temporary, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=BEST_COLUMNS)
        writer.writeheader()
        writer.writerows(best)
    os.replace(temporary, os.path.join(session, "leaderboard", "progress-best.csv"))
    return len(best)


def backfill(session: str) -> int:
    lists = Lists(session)
    leaderboard = os.path.join(session, "leaderboard")
    rows = []
    with open(os.path.join(leaderboard, "rounds.jsonl"), encoding="utf-8") as handle:
        for line in handle:
            if line.strip() and (row := round_row(json.loads(line), lists)):
                rows.append(row)
    # Each refit printed its ratings to a log; anchored.json itself is overwritten at every refit.
    for log in sorted(glob.glob(os.path.join(session, "build-worktree", "runs", "*.log"))):
        ratings, games = parse_fit_log(log)
        if any(name.endswith("#final") for name in ratings):
            when = datetime.datetime.fromtimestamp(os.path.getmtime(log), datetime.timezone.utc)
            rows += refit_rows(pt(when), ratings, games, lists, f"Maia-anchored refit, backfilled from {os.path.basename(log)}")
    rows += h2h_rows(_read_json(os.path.join(leaderboard, "head-to-head.json")))
    anchored = os.path.join(leaderboard, "anchored.json")  # only the latest refit's file still exists
    if os.path.exists(anchored):
        stamp = datetime.datetime.fromtimestamp(os.path.getmtime(anchored), PT).strftime("%Y%m%d-%H%M")
        copy = os.path.join(leaderboard, "anchored-history", f"anchored-{stamp}.json")
        if not os.path.exists(copy):
            os.makedirs(os.path.dirname(copy), exist_ok=True)
            with open(anchored, encoding="utf-8") as source, open(copy, "w", encoding="utf-8") as target:
                target.write(source.read())
    rows.sort(key=lambda row: row["time_pt"])
    written = append(os.path.join(leaderboard, "progress.csv"), rows)
    write_best(session)
    return written


def main() -> None:
    if len(sys.argv) != 3 or sys.argv[1] != "backfill":
        sys.exit(__doc__)
    print(backfill(sys.argv[2]), "rows written")


if __name__ == "__main__":
    main()
