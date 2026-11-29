import json
import os
import subprocess

import pytest

from tools import self_test


def _session(tmp_path):
    sandbox = tmp_path / "open" / "neon-2"
    sandbox.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(sandbox)], check=True)
    (sandbox / "engine.json").write_text(json.dumps({"name": "x", "command": ["./run.sh"]}))
    subprocess.run(["git", "-C", str(sandbox), "add", "."], check=True)
    subprocess.run(["git", "-C", str(sandbox), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "a"],
                   check=True)
    commit = subprocess.run(["git", "-C", str(sandbox), "rev-parse", "HEAD"], capture_output=True, text=True,
                            check=True).stdout.strip()
    return str(tmp_path), commit


def test_a_match_request_is_checked_and_queued(tmp_path) -> None:
    session, commit = _session(tmp_path)
    job = self_test.submit(session, {"action": "match", "provider": "neon", "sandbox": "neon-2", "commit_a": commit,
                                     "stockfish_rung": 2500, "games": 20, "threads": 8})
    assert job.startswith("neon-st-")
    assert self_test.read(session, "neon", job)["status"] == "queued"
    queued = json.load(open(os.path.join(session, "self-tests", "requests", f"{job}.json")))
    assert queued["stockfish_rung"] == "sf:2500" and queued["games"] == 20
    with pytest.raises(ValueError):  # another provider cannot read it
        self_test.read(session, "astra", job)


@pytest.mark.parametrize("change, reason", [
    ({"sandbox": "astra"}, "own line folders"),
    ({"provider": "astra"}, "own line folders"),
    ({"commit_a": "deadbeef"}, "commit_a"),
    ({"games": 3}, "even"),
    ({"games": 402}, "even"),
    ({"threads": 9}, "threads"),
    ({"stockfish_rung": "uci:/bin/sh"}, "stockfish_rung"),
    ({"commit_b": "0" * 40}, "exactly one"),
    ({"first_pair": 195}, "200 dev book"),
])
def test_bad_match_requests_are_refused(tmp_path, change, reason) -> None:
    session, commit = _session(tmp_path)
    request = {"action": "match", "provider": "neon", "sandbox": "neon-2", "commit_a": commit,
               "stockfish_rung": "sf:2500", "games": 20, "threads": 1, **change}
    with pytest.raises(ValueError, match=reason):
        self_test.validate(session, request)


def test_analysis_reaches_only_the_authors_own_development_and_self_test_games(tmp_path) -> None:
    session, _ = _session(tmp_path)
    results = tmp_path / "open-queue" / "results"
    results.mkdir(parents=True)
    pgn = '[Event "x"]\n[Result "0-1"]\n\n1. f3 e5 2. g4 Qh4# 0-1\n'
    (results / "neon-open-0007-abc.json").write_text(json.dumps(
        {"book": "dev", "lists": {"multi-CPU": {"lost_games": [{"id": "loss-1", "pgn": pgn}]}}}))
    (results / "astra-open-0007-abc.json").write_text(json.dumps(
        {"book": "dev", "lists": {"multi-CPU": {"lost_games": [{"id": "loss-1", "pgn": pgn}]}}}))
    ok = self_test.validate(session, {"action": "analyze", "provider": "neon",
                                      "positions": [{"source": "neon-open-0007-abc", "game": "loss-1", "ply": 3}]})
    assert ok["positions"][0]["ply"] == 3
    for source in ("astra-open-0007-abc", "neon-open-0008-abc"):
        with pytest.raises(ValueError, match="not one of your own"):
            self_test.validate(session, {"action": "analyze", "provider": "neon",
                                         "positions": [{"source": source, "game": "loss-1", "ply": 3}]})
    # confirmation games are never reachable: they live under confirmations/, which the tool does not read
    (tmp_path / "open-queue" / "results" / "neon-open-0009-abc.json").write_text(json.dumps(
        {"book": "final", "lists": {"multi-CPU": {"lost_games": [{"id": "loss-1", "pgn": pgn}]}}}))
    with pytest.raises(ValueError, match="not one of your own"):
        self_test.validate(session, {"action": "analyze", "provider": "neon",
                                     "positions": [{"source": "neon-open-0009-abc", "game": "loss-1", "ply": 1}]})


@pytest.mark.parametrize("local, backend", [(True, "local"), (False, "modal")])
def test_analysis_runs_on_modal_when_the_load_is_too_high(tmp_path, monkeypatch, local, backend) -> None:
    from hwchess import modal_backend, review
    session, _ = _session(tmp_path)
    results = tmp_path / "open-queue" / "results"
    results.mkdir(parents=True)
    pgn = '[Event "x"]\n[Result "0-1"]\n\n1. f3 e5 2. g4 Qh4# 0-1\n'
    (results / "neon-open-0007-abc.json").write_text(json.dumps(
        {"book": "dev", "lists": {"multi-CPU": {"lost_games": [{"id": "loss-1", "pgn": pgn}]}}}))
    calls = []
    fake = lambda where: (lambda fens, nodes: calls.append(where) or [{"eval_centipawns": 0} for _ in fens])  # noqa: E731
    monkeypatch.setattr(review, "analyse_fens", fake("local"))
    monkeypatch.setattr(modal_backend, "analyse_fens", fake("modal"))
    monkeypatch.setattr(self_test, "local_allowed", lambda: local)
    job = self_test.submit(session, {"action": "analyze", "provider": "neon",
                                     "positions": [{"source": "neon-open-0007-abc", "game": "loss-1", "ply": 3}]})
    self_test.run_job(session, job)
    result = self_test.read(session, "neon", job)
    assert result["status"] == "done" and result["book"] == "dev" and result["backend"] == backend
    assert calls == [backend] and result["positions"][0]["played_move"] == "Qh4#"


def test_a_job_runs_once_and_its_games_are_not_repeated(tmp_path, monkeypatch) -> None:
    session, commit = _session(tmp_path)
    job = self_test.submit(session, {"action": "match", "provider": "neon", "sandbox": "neon-2", "commit_a": commit,
                                     "stockfish_rung": 2500, "games": 2, "threads": 1})
    work = tmp_path / "self-tests" / "work"
    (work / f"{job}.lock").write_text(str(os.getpid() + 0))  # a live owner: this test process
    monkeypatch.setattr(self_test, "_run_job", lambda *a: (_ for _ in ()).throw(AssertionError("ran twice")))
    monkeypatch.setattr(self_test.os, "getpid", lambda: 1)  # this "process" is someone else
    self_test.run_job(session, job)  # returns without running
    assert self_test.read(session, "neon", job)["status"] == "running"


def test_fresh_job_without_a_lock_is_dispatched(tmp_path, monkeypatch) -> None:
    import types
    session, commit = _session(tmp_path)
    job = self_test.submit(session, {"action": "match", "provider": "neon", "sandbox": "neon-2",
        "commit_a": commit, "stockfish_rung": 2500, "games": 2, "threads": 1})
    assert not self_test._alive(0)
    assert not self_test._alive(-1)
    calls = []
    monkeypatch.setattr(self_test.subprocess, "Popen", lambda argv, **kw:
                        calls.append(argv) or types.SimpleNamespace(pid=os.getpid(), poll=lambda: None))
    class EndIteration(Exception):
        pass
    monkeypatch.setattr(self_test.time, "sleep", lambda seconds: (_ for _ in ()).throw(EndIteration()))
    with pytest.raises(EndIteration):
        self_test.serve(session, jobs=1)
    assert len(calls) == 1 and calls[0][-1] == job
    assert self_test.read(session, "neon", job)["status"] == "running"


def test_duplicate_pgns_are_dropped(tmp_path, monkeypatch) -> None:
    import types
    from hwchess import match
    session, commit = _session(tmp_path)
    game = lambda r: f'[Event "x"]\n[Round "{r}"]\n[Result "1-0"]\n\n1. e4 1-0'  # noqa: E731
    pgn = tmp_path / "games.pgn"
    pgn.write_text("\n\n".join([game("1.1"), game("1.2"), game("1.1"), game("1.2")]) + "\n")
    summary = types.SimpleNamespace(pgn_path=str(pgn), wins=2, draws=0, losses=0, score=1.0, elo_diff=float("inf"),
                                    elo_ci95=(-200.0, float("inf")), player_failures=0, opponent_failures=0)
    monkeypatch.setattr(match, "run_match", lambda config: summary)
    monkeypatch.setattr(self_test, "_export", lambda sandbox, commit, destination, name: commit)
    request = self_test.validate(session, {"action": "match", "provider": "neon", "sandbox": "neon-2",
                                           "commit_a": commit, "stockfish_rung": 2500, "games": 2, "threads": 1})
    result = self_test._run_match(session, {**request, "job": "neon-st-1"}, str(tmp_path / "w"))
    assert [g["id"] for g in result["games"]] == ["game-1", "game-2"]


def test_an_analysis_request_may_name_its_own_line(tmp_path) -> None:
    session, _ = _session(tmp_path)
    results = tmp_path / "open-queue" / "results"
    results.mkdir(parents=True)
    pgn = '[Event "x"]\n[Result "0-1"]\n\n1. f3 e5 2. g4 Qh4# 0-1\n'
    (results / "neon-open-0007-abc.json").write_text(json.dumps(
        {"book": "dev", "lists": {"multi-CPU": {"lost_games": [{"id": "loss-1", "pgn": pgn}]}}}))
    request = {"action": "analyze", "provider": "neon", "positions": [{"source": "neon-open-0007-abc", "game": "loss-1", "ply": 1}]}
    assert self_test.validate(session, {**request, "sandbox": "neon-2"})["sandbox"].endswith("neon-2")
    assert "sandbox" not in self_test.validate(session, request)
    with pytest.raises(ValueError, match="own line folders"):
        self_test.validate(session, {**request, "sandbox": "astra"})


def test_a_match_may_play_one_of_the_authors_own_entries(tmp_path) -> None:
    session, commit = _session(tmp_path)
    src = tmp_path / "open-work" / "neon-open-0013-abc" / "src"
    src.mkdir(parents=True)
    (src / "engine.json").write_text(json.dumps({"name": "x", "command": ["./run.sh"]}))
    base = {"action": "match", "provider": "neon", "sandbox": "neon-2", "commit_a": commit, "games": 2, "threads": 8}
    assert self_test.validate(session, {**base, "entry_b": "neon-open-0013-abc"})["entry_b"] == "neon-open-0013-abc"
    for bad in ("astra-open-0013-abc", "neon-open-0099-abc"):
        with pytest.raises(ValueError, match="entry_b"):
            self_test.validate(session, {**base, "entry_b": bad})
    with pytest.raises(ValueError, match="exactly one"):
        self_test.validate(session, {**base, "entry_b": "neon-open-0013-abc", "stockfish_rung": 2500})
