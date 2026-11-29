import json
import math
import os
import shutil

import pytest

from hwchess import elo, net
from hwchess.match import MatchConfig, load_openings, make_player, pair_scores, player_id, run_match
from hwchess.anchors import material_weights

ROOT = os.path.join(os.path.dirname(__file__), "..")
DEV_BOOK = os.path.join(ROOT, "books", "dev.epd")


def test_elo_from_score() -> None:
    assert elo.elo_from_score(0.5) == 0.0
    assert elo.elo_from_score(0.75) == pytest.approx(190.85, abs=0.01)
    assert elo.elo_from_score(0.0) == -math.inf and elo.elo_from_score(1.0) == math.inf


def test_elo_vs_anchor_interval_contains_estimate() -> None:
    scores = [0.5, 1.0, 0.25, 0.75, 0.5, 0.5, 0.75, 0.25, 1.0, 0.5]
    estimate = elo.elo_vs_anchor(scores, anchor_elo=1320.0)
    assert estimate.pairs == 10 and estimate.score == pytest.approx(0.6)
    assert estimate.low < estimate.elo < estimate.high
    assert estimate.elo == pytest.approx(1320.0 + elo.elo_from_score(0.6))


def test_elo_at_zero_score_gives_one_sided_bound() -> None:
    estimate = elo.elo_vs_anchor([0.0] * 20, anchor_elo=1320.0)
    assert estimate.elo == -math.inf and estimate.low == -math.inf
    assert estimate.high == pytest.approx(1320.0 + elo.elo_from_score(1 - 0.05 ** (1 / 40)))


def test_combined_elo_recovers_a_known_rating() -> None:
    true_rating = 1500.0
    groups = {anchor: [elo.expected_score(true_rating, anchor)] * 50 for anchor in (1320.0, 1500.0, 1700.0)}
    estimate = elo.combined_elo(groups, resamples=200)
    assert estimate.elo == pytest.approx(true_rating, abs=0.01)
    assert estimate.low == pytest.approx(true_rating, abs=0.01)


def test_books_are_disjoint_and_parse() -> None:
    dev = load_openings(DEV_BOOK)
    held_out = load_openings(os.path.join(ROOT, "books", "eval.epd"))
    assert len(dev) == 200 and len(held_out) == 2000
    assert not {fen for _, fen in dev} & {fen for _, fen in held_out}
    checks = load_openings(os.path.join(ROOT, "books", "heldout.epd"))
    final = load_openings(os.path.join(ROOT, "books", "final.epd"))
    assert checks == held_out[:1000] and final == held_out[1000:1200]
    assert not {fen for _, fen in checks} & {fen for _, fen in final}


def _material_file(tmp_path) -> tuple[str, str]:
    material, zero = str(tmp_path / "material.npz"), str(tmp_path / "zero.npz")
    net.save_weights(material, material_weights())
    net.save_weights(zero, net.zero_weights())
    return material, zero


def test_net_vs_net_match_writes_logs_and_resumes(tmp_path) -> None:
    material, zero = _material_file(tmp_path)
    config = MatchConfig(weights_path=material, arm="A", opponent=f"net:{zero}:A", openings=DEV_BOOK,
                         pairs=2, out_dir=str(tmp_path / "run"), max_plies=120)
    summary = run_match(config)
    assert summary.wins + summary.draws + summary.losses == 4 and summary.pairs == 2
    with open(summary.games_path, encoding="utf-8") as handle:
        records = [json.loads(line) for line in handle]
    assert sorted((record["pair"], record["net_is_white"]) for record in records) == [
        (0, False), (0, True), (1, False), (1, True)]
    assert len(pair_scores(records)) == 2
    with open(summary.pgn_path, encoding="utf-8") as handle:
        pgn = handle.read()
    assert pgn.count("[Event ") == 4 and "[WeightsSha256 " in pgn and '[SetUp "1"]' in pgn
    again = run_match(config)  # nothing left to play
    assert (again.wins, again.draws, again.losses) == (summary.wins, summary.draws, summary.losses)


@pytest.mark.skipif(shutil.which("stockfish") is None, reason="stockfish not installed")
def test_one_pair_against_stockfish(tmp_path) -> None:
    material, _ = _material_file(tmp_path)
    summary = run_match(MatchConfig(weights_path=material, arm="B", opponent="sf:1320", openings=DEV_BOOK,
                                    pairs=1, out_dir=str(tmp_path / "sf"), opponent_nodes=2000, max_plies=60))
    assert summary.wins + summary.draws + summary.losses == 2
    assert summary.anchor_elo == 1320.0 and summary.opponent_failures == 0


def test_fit_ratings_recovers_a_chain_of_players() -> None:
    truth = {"anchor": 1320.0, "middle": 1100.0, "bottom": 800.0, "top": 1500.0}
    chain = [("middle", "anchor"), ("bottom", "middle"), ("top", "anchor"), ("top", "middle")]
    pairings = [(a, b, [elo.expected_score(truth[a], truth[b])] * 40) for a, b in chain]
    ratings = elo.fit_ratings(pairings, fixed={"anchor": 1320.0})
    for name, rating in truth.items():
        assert ratings[name] == pytest.approx(rating, abs=0.5)
    estimates = elo.bootstrap_ratings(pairings, {"anchor": 1320.0}, resamples=50)
    assert estimates["bottom"].low <= estimates["bottom"].elo <= estimates["bottom"].high
    assert estimates["bottom"].pairs == 40


def test_weak_anchor_players_run_and_are_seeded(tmp_path) -> None:
    config = MatchConfig(weights_path="", arm="B", player="greedy", opponent="mix:0.5:random",
                         openings=DEV_BOOK, pairs=2, out_dir=str(tmp_path / "a"), max_plies=80)
    first = run_match(config)
    second = run_match(MatchConfig(**{**config.__dict__, "out_dir": str(tmp_path / "b")}))
    assert first.player_id == "greedy" and first.opponent_id == "mix:0.5:random"
    with open(first.games_path, encoding="utf-8") as a, open(second.games_path, encoding="utf-8") as b:
        moves_a = sorted(json.loads(line)["moves"] for line in a)
        moves_b = sorted(json.loads(line)["moves"] for line in b)
    assert moves_a == moves_b  # the same seeds give the same games


def test_adaptive_match_moves_toward_the_right_rung(tmp_path) -> None:
    from hwchess.adaptive import AdaptiveConfig, run_adaptive

    material, _ = _material_file(tmp_path)
    result = run_adaptive(AdaptiveConfig(
        weights_path=material, arm="A", openings=DEV_BOOK, out_dir=str(tmp_path / "adaptive"),
        min_games=12, batch_pairs=2, start_elo=0.0,
        rungs=(("random", 0.0), ("mix:0.5:greedy", 300.0), ("greedy", 600.0)),
    ))
    assert result.games >= 12 and result.wins + result.draws + result.losses == result.games
    assert result.matches and all(match["run_dir"] for match in result.matches)
    assert len(result.lost_pgns) == result.losses
    assert os.path.exists(os.path.join(result.out_dir, "adaptive.json"))


def test_rounds_file_keeps_best_so_far(tmp_path) -> None:
    from hwchess.adaptive import AdaptiveConfig, AdaptiveResult, best_so_far, record_round

    rounds = str(tmp_path / "rounds.jsonl")
    config = AdaptiveConfig(weights_path="w.npz", arm="B", openings=DEV_BOOK, out_dir="out")
    for round_number, rating in enumerate((1400.0, 1550.0, 1500.0)):
        result = AdaptiveResult("net:abc:B:d2", rating, (rating - 80, rating + 80), 100, 50, 10, 40, [], [], "out")
        record_round(rounds, "model-x", round_number, config, result, track="FIXED")
    record_round(rounds, "model-x", 3, config,
                 AdaptiveResult("net:abc:B:d2", 1900.0, (1800.0, 2000.0), 400, 1, 1, 1, [], [], "out"), book="final")
    best = best_so_far(rounds, "model-x", "B")
    assert best is not None and best["round"] == 1 and best["elo"] == 1550.0
    assert best_so_far(rounds, "model-y", "B") is None


@pytest.mark.skipif(shutil.which("stockfish") is None, reason="stockfish not installed")
def test_lost_game_gets_engine_comments() -> None:
    from hwchess.review import annotate_losses

    # White hangs the queen and is mated; White is the losing side.
    pgn = ('[Result "0-1"]\n\n1. e4 e5 2. Qh5 Nc6 3. Qxf7+ Kxf7 4. f3 Qh4+ 5. Ke2 Nd4+ '
           '6. Kd3 Qe1 7. c3 Qe2# 0-1\n')
    (annotated,) = annotate_losses([pgn], nodes=2000)
    assert "mistake: evaluation" in annotated and "engine preferred" in annotated
    assert annotated.count("mistake:") <= 5


def test_evaluate_submission_returns_author_feedback(tmp_path, monkeypatch) -> None:
    from hwchess import adaptive

    material, _ = _material_file(tmp_path)
    # Python-only rungs from a ladder file keep the test fast.
    ladder = tmp_path / "ladder.json"
    ladder.write_text(json.dumps({"ratings": {"random": {"elo": 1300.0}, "greedy": {"elo": 1340.0}}}))
    monkeypatch.setattr(adaptive, "STOCKFISH_RUNG_ELOS", ())
    monkeypatch.setattr(adaptive, "TOP_RUNGS", ())
    feedback = adaptive.evaluate_submission(material, str(tmp_path / "round"), arm="A", min_games=8,
                                            openings=DEV_BOOK, ladder_path=str(ladder))
    assert feedback["book"] == "dev" and feedback["games"] >= 8
    assert set(feedback["estimate"]) == {"elo", "low", "high", "one_sided"}
    assert len(feedback["lost_games"]) == feedback["losses"]
    assert all(game["analysis"] is None for game in feedback["lost_games"])
    json.dumps(feedback, allow_nan=False)  # JSON-serializable without infinities


class _FakeRaw:
    """Stands in for the raw model player: slow, exempt from the clock, optionally blocked."""

    external = True
    clock_exempt = True
    blocked_after: int | None = None
    moves = 0

    def __init__(self, provider: str, directory: str) -> None:
        self.name = provider + " raw"

    def new_game(self, seed: str = "") -> None:
        pass

    def choose(self, board, limit=None):
        import time as time_module

        type(self).moves += 1
        if self.blocked_after is not None and type(self).moves > self.blocked_after:
            raise RuntimeError("transport blocked")
        time_module.sleep(0.4)
        return min(board.legal_moves, key=lambda move: move.uci())

    def close(self) -> None:
        pass


def test_a_clock_exempt_player_is_not_flagged() -> None:
    import chess

    from hwchess.anchors import RandomPlayer
    from hwchess.match import play_game

    record = play_game(_FakeRaw("model", ""), RandomPlayer("random"), chess.STARTING_FEN, 10, clock=(1.0, 0.1))
    assert record["termination"] == "max plies" and record["white_seconds"] > 1.5


def test_head_to_head_stops_unscored_when_the_transport_is_blocked_and_resumes(tmp_path, monkeypatch) -> None:
    import transport.raw_play
    from tools import head_to_head

    monkeypatch.setattr(transport.raw_play, "RawSubscriptionPlayer", _FakeRaw)
    monkeypatch.setattr(head_to_head, "BASE_PAIRS", 1)
    monkeypatch.setattr(head_to_head, "EXTENDED_PAIRS", 1)
    monkeypatch.setattr(_FakeRaw, "blocked_after", 3)
    monkeypatch.setattr(_FakeRaw, "moves", 0)
    config = MatchConfig("", "B", f"raw:model:{tmp_path / 'logs'}", "books/dev.epd", 1, str(tmp_path / "run"),
                         player="greedy", clock_seconds=10.0, increment_seconds=0.1, max_plies=6)
    row = head_to_head.run_head_to_head(config)
    assert row["status"] == "stopped" and row["games"] == 1 and row["opponent_id"] == "raw:model"
    monkeypatch.setattr(_FakeRaw, "blocked_after", None)
    row = head_to_head.run_head_to_head(config)
    assert row["status"] == "complete" and row["games"] == 2 and row["pairs"] == 1
    head_to_head.store_result(str(tmp_path / "results.json"), "model:FIXED", row)
    head_to_head.store_result(str(tmp_path / "results.json"), "other:FIXED", {**row, "player_id": "other"})
    assert set(json.loads((tmp_path / "results.json").read_text())) == {"model:FIXED", "other:FIXED"}
    head_to_head.store_result(str(tmp_path / "results.json"), "model:FIXED:renamed", row)  # same player, new key
    assert set(json.loads((tmp_path / "results.json").read_text())) == {"model:FIXED:renamed", "other:FIXED"}


def test_a_fixed_track_net_is_not_debited_on_the_clock(tmp_path) -> None:
    import chess

    from hwchess.anchors import RandomPlayer
    from hwchess.match import play_game
    from hwchess.players import SearchPlayer

    player = SearchPlayer(net.Net(material_weights()))
    record = play_game(player, RandomPlayer("random"), chess.STARTING_FEN, 12, clock=(0.0001, 0.0))
    assert record["termination"] == "max plies"


def test_diluted_external_player_forwards_clock_without_starting_engine() -> None:
    from hwchess.anchors import MixPlayer
    import chess
    import chess.engine
    class Inner:
        external = True
        def choose(self, board, limit):
            assert limit.white_clock == 10 and limit.white_inc == .1
            return chess.Move.from_uci('e2e4')
    player = MixPlayer(Inner(), 0, 'clocked')
    assert player.choose(chess.Board(), chess.engine.Limit(white_clock=10, white_inc=.1)).uci() == 'e2e4'


def test_joint_fit_converges_along_a_long_chain() -> None:
    import random as random_module

    rng = random_module.Random(1)
    true = {f"p{i}": 1000.0 + 200.0 * i for i in range(8)}
    pairings = []
    for i in range(7):
        expected = elo.expected_score(true[f"p{i}"], true[f"p{i + 1}"])
        pairings.append((f"p{i}", f"p{i + 1}", [expected] * 40))
    fitted = elo.fit_ratings(pairings, {"p0": 1000.0})
    assert abs(fitted["p7"] - true["p7"]) < 1.0
    noisy = [(a, b, [min(1.0, max(0.0, s + rng.choice((-0.25, 0.25)))) for s in scores]) for a, b, scores in pairings]
    estimate = elo.bootstrap_ratings(noisy, {"p0": 1000.0}, resamples=60)["p7"]
    assert estimate.low <= estimate.elo <= estimate.high


def test_raw_spec_passes_the_reasoning_effort(tmp_path, monkeypatch) -> None:
    import transport.raw_play

    seen = []

    class _Recorder:
        def __init__(self, provider, directory, **kwargs):
            seen.append((provider, kwargs))
            self.name = ""

    monkeypatch.setattr(transport.raw_play, "RawSubscriptionPlayer", _Recorder)
    config = MatchConfig("", "B", "greedy", "books/dev.epd", 1, str(tmp_path), clock_seconds=10.0, increment_seconds=0.1)
    make_player(f"raw:neon@low:{tmp_path}", config)
    make_player(f"raw:astra:{tmp_path}", config)
    assert seen == [("neon", {"effort": "low"}), ("astra", {})]
    assert player_id(f"raw:neon@low:{tmp_path}", config) == "raw:neon@low"


def test_stored_head_to_head_rows_keep_each_raw_effort(tmp_path) -> None:
    from tools import head_to_head

    path = str(tmp_path / "results.json")
    head_to_head.store_result(path, "neon:OPEN:e", {"player_id": "open:e", "games": 0})  # older row, no effort
    head_to_head.store_result(path, "neon:OPEN:e@low", {"player_id": "open:e", "raw_effort": "low", "games": 1})
    assert set(json.loads(open(path).read())) == {"neon:OPEN:e", "neon:OPEN:e@low"}
    head_to_head.store_result(path, "neon:OPEN:e:new", {"player_id": "open:e", "raw_effort": "high", "games": 2})
    assert set(json.loads(open(path).read())) == {"neon:OPEN:e:new", "neon:OPEN:e@low"}


def test_top_rungs_extend_the_ladder_above_sf_3190() -> None:
    from hwchess import adaptive

    rungs = adaptive.reference_rungs(adaptive.AdaptiveConfig(weights_path="", arm="B", openings="", out_dir=""))
    assert max(rungs.values()) > 3190 and rungs["sf:3190"] == 3190.0
    config = MatchConfig("", "B", "greedy", "books/dev.epd", 1, "", clock_seconds=10.0, increment_seconds=0.1, threads=8)
    assert player_id("sfskill:20@10000/t1", config) == "sfskill:20@10000"
    assert player_id("sfskill:20/t1", config) == "sfskill:20@10+0.1"


def test_progress_report_never_replaces_a_finished_row(tmp_path) -> None:
    from tools import head_to_head

    path = str(tmp_path / "results.json")
    head_to_head.store_result(path, "astra:OPEN:e", {"player_id": "open:e", "status": "complete", "games": 20})
    head_to_head.store_result(path, "astra:OPEN:e", {"player_id": "open:e", "status": "running", "games": 19},
                              keep_complete=True)
    assert json.loads(open(path).read())["astra:OPEN:e"]["status"] == "complete"
