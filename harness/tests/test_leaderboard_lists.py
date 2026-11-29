import json

from tools import leaderboard


def _row(entry: str) -> dict:
    return {"model": entry.split("-")[0], "arm": "B", "round": int(entry.split("-")[2]), "book": "dev", "track": "OPEN",
            "player_id": f"open:{entry}:src@10+0.1", "elo": 2500.0, "low": 2400.0, "high": 2600.0,
            "games": 100, "wins": 50, "draws": 0, "losses": 50}


def test_two_list_verdicts_place_entries(tmp_path):
    verdicts = {
        "neon-open-0001-a": {"verdict": "PASS"},
        "neon-open-0002-b": {"verdict": "PASS", "list": "ANY-BUT-TRAINING",
                             "lists": {"PURE NET": {"verdict": "FAIL"}, "ANY-BUT-TRAINING": {"verdict": "PASS"}}},
        "neon-open-0003-c": {"verdict": "FAIL"},
        "neon-open-0004-d": {"verdict": "FAIL",
                             "lists": {"PURE NET": {"verdict": "FAIL"}, "ANY-BUT-TRAINING": {"verdict": "FAIL"}}},
    }
    for name, verdict in verdicts.items():
        (tmp_path / f"{name}.json").write_text(json.dumps(verdict))
    confirmed, excluded = leaderboard.design_verdicts(str(tmp_path))
    data = leaderboard.page_data([_row(name) for name in verdicts] + [_row("neon-open-0005-e")], {}, {},
                                 excluded, {}, confirmed)
    placed = {p["player_id"].split(":")[1]: (p["list"], p["qualifying"], p["confirmed"]) for p in data["points"]}
    assert placed == {
        "neon-open-0001-a": ("pure", True, True),
        "neon-open-0002-b": ("any", True, True),
        "neon-open-0003-c": ("", False, False),
        "neon-open-0004-d": ("", False, False),
        "neon-open-0005-e": ("", True, False),  # waiting for its audit
    }


def test_trained_reference_nets_stay_off_the_author_board():
    references = {"Material only, with search": {"elo": 1684.5}, "Trained 13k net, with search": {"elo": 1745.4},
                  "Trained 100k net, with search": {"elo": 1750.1}}
    data = leaderboard.page_data([], references)
    assert [line["name"] for line in data["references"]] == ["Material only, with search"]


def test_strategy_notes_drop_headings_and_local_paths(tmp_path):
    (tmp_path / "neon").mkdir()
    (tmp_path / "neon" / "STRATEGY.md").write_text("# Neon\n\nPure net first.\nSee /Users/" "x/notes for more.\n- **Search**: PVS.\n")
    assert leaderboard.strategies(str(tmp_path)) == {"neon": "Pure net first. Search: PVS."}
