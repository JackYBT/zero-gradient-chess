from hwchess import match


def _config(threads: int) -> match.MatchConfig:
    return match.MatchConfig(weights_path="", arm="B", opponent="", openings="", pairs=1, out_dir="",
                             clock_seconds=10, increment_seconds=0.1, threads=threads)


def test_thread_suffix_gives_a_stockfish_player_its_own_thread_count(monkeypatch):
    built = []
    monkeypatch.setattr(match, "EnginePlayer", lambda command, options, nodes, name, **kw: built.append((options, name)))
    config = _config(8)
    assert match.player_id("sf:2700", config) == "sf:2700@10+0.1x8t"
    assert match.player_id("sf:2700/t1", config) == "sf:2700@10+0.1"
    match.make_player("sf:2700/t1", config)
    match.make_player("sf:2700", config)
    assert [options["Threads"] for options, _ in built] == [1, 8]
    assert built[0][1] == "sf:2700@10+0.1"


def test_node_limited_rungs_keep_their_thread_count_in_the_identity() -> None:
    from hwchess.match import MatchConfig, player_id
    base = dict(weights_path="", arm="B", opponent="", openings="", pairs=1, out_dir="")
    config = MatchConfig(**base, threads=8)
    assert player_id("sfskill:20@50000/t1", config) == "sfskill:20@50000"
    assert player_id("sfskill:20@50000/t8", config) == "sfskill:20@50000x8t"
    assert player_id("sfskill:20@50000", MatchConfig(**base)) == "sfskill:20@50000"
