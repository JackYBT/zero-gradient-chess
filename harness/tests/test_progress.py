"""The progress history for the progress graph: one row per rating event, append-only, with a best-so-far series."""
import csv
import datetime
import json

from tools import progress


def _session(tmp_path):
    session = tmp_path / "session"
    (session / "leaderboard").mkdir(parents=True)
    (session / "open-queue" / "design-verdicts").mkdir(parents=True)
    (session / "open-queue" / "design-verdicts" / "fable-open-0001-aa.json").write_text(json.dumps(
        {"lists": {"PURE NET": {"verdict": "FAIL"}, "ANY-BUT-TRAINING": {"verdict": "PASS"}}}))
    (session / "open-queue" / "design-verdicts" / "neon-open-0002-bb.json").write_text(json.dumps({"verdict": "PASS"}))
    rounds = [
        {"model": "fable", "round": 1, "arm": "OPEN", "book": "dev", "track": "OPEN", "time": "2026-11-28T20:00:00Z",
         "player_id": "open:fable-open-0001-aa:src@10+0.1x8t", "elo": 3001.0, "low": 2900.0, "high": 3100.0,
         "games": 100, "wins": 80, "draws": 10, "losses": 10, "threads": 8},
        {"model": "neon", "round": 2, "arm": "OPEN", "book": "final", "track": "OPEN", "time": "2026-11-28T21:00:00Z",
         "player_id": "open:neon-open-0002-bb:src@10+0.1", "elo": 2800.0, "low": 2770.0, "high": 2830.0,
         "games": 400, "wins": 150, "draws": 100, "losses": 150, "threads": 1},
        {"model": "astra", "round": 0, "arm": "B", "book": "rounds", "time": "2026-11-28T08:00:00Z",
         "player_id": "net:abc:B:d2", "elo": 1500.0, "low": 1400.0, "high": 1600.0, "games": 50,
         "wins": 30, "draws": 5, "losses": 15},
    ]
    (session / "leaderboard" / "rounds.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rounds))
    (session / "leaderboard" / "head-to-head.json").write_text(json.dumps({"fable:OPEN:x": {
        "model": "fable", "status": "complete", "player_id": "open:fable-open-0001-aa:fable-open-0001-aa@10+0.1",
        "games": 20, "wins": 20, "draws": 0, "losses": 0, "elo_diff": None, "elo_diff_low": 316.6,
        "elo_diff_high": None, "raw_effort": "high", "updated": "2026-11-28T22:00:00Z"}}))
    runs = session / "build-worktree" / "runs"
    runs.mkdir(parents=True)
    (runs / "refit-1.log").write_text(
        "open:fable-open-0001-aa:src@10+0.1x8t#final    3150  [3060, 3290]\n"
        "open:neon-open-0002-bb:src@10+0.1#final    2950  [2860, 3080]\n"
        "sf:3000@10+0.1x8t                                3170  [3090, 3320]\n"
        "  open:fable-open-0001-aa:src@10+0.1x8t#final vs sf:3000@10+0.1x8t: 176.0 of 400 games\n")
    return session


def _rows(path):
    with open(path, newline="") as handle:
        return list(csv.DictReader(handle))


def test_backfill_writes_one_row_per_event_and_is_idempotent(tmp_path) -> None:
    session = _session(tmp_path)
    assert progress.backfill(str(session)) == 6
    assert progress.backfill(str(session)) == 0  # running it again adds nothing
    rows = _rows(session / "leaderboard" / "progress.csv")
    assert list(rows[0]) == progress.COLUMNS
    by_kind = {(r["kind"], r["entry_id"]): r for r in rows}
    dev = by_kind[("dev100", "fable-open-0001-aa")]
    assert (dev["list"], dev["cpus"], dev["scale"], dev["time_pt"]) == ("ANY_BUT_TRAINING", "8", "sf_ladder", "2026-11-28 12:00:00")
    assert by_kind[("confirmed400", "neon-open-0002-bb")]["list"] == "PURE_NET"
    assert by_kind[("dev100", "net:abc:B:d2")]["list"] == "PURE_NET"
    refit = by_kind[("refit", "fable-open-0001-aa")]
    assert (refit["elo"], refit["low"], refit["scale"], refit["games"], refit["cpus"]) == ("3150.0", "3060.0", "maia_anchored", "400", "8")
    h2h = by_kind[("h2h_raw", "fable-open-0001-aa")]
    assert (h2h["list"], h2h["elo"], h2h["low"], h2h["scale"]) == ("RAW", "", "316.6", "elo_difference")
    assert ("refit", "sf:3000@10+0.1x8t") not in by_kind  # only #final ratings are snapshotted


def test_refit_snapshot_saves_a_dated_copy_and_the_best_series(tmp_path) -> None:
    session = _session(tmp_path)
    (session / "leaderboard" / "anchored.json").write_text("{}")
    when = datetime.datetime(2026, 11, 29, 2, 30, tzinfo=datetime.timezone.utc)
    written = progress.record_refit(str(session), ratings={
        "open:fable-open-0001-aa:src@10+0.1x8t#final": (3200.0, 3100.0, 3300.0),
        "open:fable-open-0009-cc:src@10+0.1x8t#final": (3000.0, 2900.0, 3100.0)}, games={}, when=when)
    assert written == 2
    assert (session / "leaderboard" / "anchored-history" / "anchored-20261128-1830.json").exists()
    best = _rows(session / "leaderboard" / "progress-best.csv")
    confirmed = [r for r in best if r["kind"] == "best_confirmed"]
    assert [(r["author"], r["list"], r["cpus"], r["entry_id"], r["elo"]) for r in confirmed] == [
        ("fable", "ANY_BUT_TRAINING", "8", "fable-open-0001-aa", "3200.0")]  # 0009 awaits audit, so it is left out
    assert {r["author"] for r in best if r["kind"] == "raw_baseline"} == {"astra", "fable", "neon"}
