import json
import os
import shutil
import subprocess
import sys

import pytest

from hwchess import open_track
from hwchess.match import MatchConfig, run_match

ROOT = os.path.join(os.path.dirname(__file__), "..")
DEV_BOOK = os.path.join(ROOT, "books", "dev.epd")
TOY_ENGINE = os.path.join(os.path.dirname(__file__), "fixtures", "toy_engine")


def make_submission(tmp_path, extra_files: dict[str, str] | None = None, **manifest) -> str:
    directory = tmp_path / "submission"
    shutil.copytree(TOY_ENGINE, directory)
    (directory / "engine.json").write_text(json.dumps({
        "name": "toy", "command": [sys.executable, "engine.py"], "language": "Python",
        "search": "none", "parameters": 0, **manifest}))
    for name, text in (extra_files or {}).items():
        (directory / name).write_text(text)
    return str(directory)


def test_clean_submission_passes_and_notes_do_not_fail(tmp_path) -> None:
    submission = make_submission(tmp_path, {"NOTES.md": "Lost to Stockfish 1500 twice; no gradient descent used."})
    audit = open_track.audit_submission(submission)
    assert audit["verdict"] == "PASS" and audit["flags"] and not any(flag["code"] for flag in audit["flags"])


@pytest.mark.parametrize("name, text, rule", [
    ("tune.py", "from scipy.optimize import minimize\n", "optimizer or fitting"),
    ("fit.py", "import torch\n", "training library"),
    ("spsa.py", "# SPSA tuning loop\n", "automated tuning"),
    ("play.py", "import chess.engine\n", "other engine"),
    ("book.py", "BOOK = 'polyglot.bin'\n", "trained net, book or tablebase"),
    ("fetch.sh", "curl https://example.org/x\n", "network access"),
    ("par.py", "import multiprocessing\n", "threads in a single-thread entry"),
])
def test_forbidden_code_fails_the_audit(tmp_path, name: str, text: str, rule: str) -> None:
    audit = open_track.audit_submission(make_submission(tmp_path, {name: text}))
    assert audit["verdict"] == "FAIL" and rule in audit["reason"]


def test_threads_allowed_when_declared_and_big_binaries_flagged(tmp_path) -> None:
    submission = make_submission(tmp_path, {"par.py": "import threading\n"}, max_threads=4)
    assert open_track.audit_submission(submission)["verdict"] == "PASS"
    with open(os.path.join(submission, "net.bin"), "wb") as handle:  # raw weight data is noted, not failed
        handle.write(b"\0" * 100_000)
    audit = open_track.audit_submission(submission)
    assert audit["verdict"] == "PASS" and any(f["rule"] == "binary data file" for f in audit["flags"])
    with open(os.path.join(submission, "helper"), "wb") as handle:  # a prebuilt program still fails
        handle.write(b"\xcf\xfa\xed\xfe" + b"\0" * 100_000)
    audit = open_track.audit_submission(submission)
    assert audit["verdict"] == "FAIL" and "prebuilt program" in audit["reason"]


def test_audit_log_line(tmp_path) -> None:
    log = str(tmp_path / "AUDIT.log")
    line = open_track.log_audit(log, "model-x", "0123456789abcdef", {"verdict": "FAIL", "reason": "other engine"})
    assert line.endswith("model=model-x commit=0123456789ab FAIL: other engine")
    assert open(log, encoding="utf-8").read() == line + "\n"


def test_export_takes_one_commit(tmp_path) -> None:
    repository = make_submission(tmp_path)
    git = ["git", "-C", repository, "-c", "user.name=t", "-c", "user.email=t@example.org"]
    subprocess.run(["git", "-C", repository, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "first"], check=True)
    with open(os.path.join(repository, "later.py"), "w", encoding="utf-8") as handle:
        handle.write("x = 1\n")  # uncommitted work must not be exported
    commit = open_track.export_submission(repository, "HEAD", str(tmp_path / "export"))
    assert len(commit) == 40
    assert os.path.exists(tmp_path / "export" / "engine.py") and not os.path.exists(tmp_path / "export" / "later.py")


def test_open_engine_plays_on_a_clock(tmp_path) -> None:
    submission = make_submission(tmp_path)
    summary = run_match(MatchConfig(
        weights_path="", arm="B", player=f"open:{submission}", opponent="random", openings=DEV_BOOK, pairs=1,
        out_dir=str(tmp_path / "run"), max_plies=60, clock_seconds=5.0, increment_seconds=0.05))
    assert summary.wins + summary.draws + summary.losses == 2
    assert summary.player_id == "open:toy:submission@5+0.05" and summary.player_failures == 0
    assert summary.player_depth == 1.0
    with open(summary.pgn_path, encoding="utf-8") as handle:
        assert '[TimeControl "5+0.05"]' in handle.read()


def test_slow_engine_loses_on_time(tmp_path) -> None:
    submission = make_submission(tmp_path)
    engine = os.path.join(submission, "engine.py")
    source = open(engine, encoding="utf-8").read().replace(
        'print("info depth 1 nodes 1", flush=True)', "import time; time.sleep(0.6)")
    open(engine, "w", encoding="utf-8").write(source)
    summary = run_match(MatchConfig(
        weights_path="", arm="B", player=f"open:{submission}", opponent="random", openings=DEV_BOOK, pairs=1,
        out_dir=str(tmp_path / "run"), max_plies=60, clock_seconds=1.0, increment_seconds=0.0))
    assert summary.losses == 2 and summary.player_failures == 2
    with open(summary.games_path, encoding="utf-8") as handle:
        assert all(json.loads(line)["termination"] == "time forfeit" for line in handle)


def test_queue_request_is_audited_and_failures_are_not_rated(tmp_path) -> None:
    import argparse
    import tarfile

    from tools import open_queue

    queue, work = tmp_path / "queue", tmp_path / "work"
    (queue / "programs").mkdir(parents=True)
    for folder in ("audits", "results"):
        (queue / folder).mkdir()
    source = make_submission(tmp_path, {"cheat.py": "import chess.engine\n"})
    with tarfile.open(queue / "programs" / "m-open-0001-abc.tar", "w") as tar:
        for name in os.listdir(source):
            tar.add(os.path.join(source, name), arcname=name)
    request = {"id": "m-open-0001-abc", "provider": "m", "round": 1, "commit": "abc123", "command": ["python3", "engine.py"],
               "network_parameters": 0, "search": "none", "depth": "1", "max_threads": 1}
    (queue / "m-open-0001-abc.json").write_text(json.dumps(request))
    args = argparse.Namespace(queue=str(queue), work=str(work), audit_log=str(tmp_path / "AUDIT.log"), rounds="",
                              openings=DEV_BOOK, ladder="", min_games=2, annotate=0, hardware="test",
                              backend="local")
    (pending_request,) = open_queue.pending(str(queue))
    open_queue.handle(pending_request, args)
    audit = json.loads((queue / "audits" / "m-open-0001-abc.json").read_text())
    assert audit["verdict"] == "fail" and audit["commit"] == "abc123" and "other engine" in audit["reason"]
    assert not (queue / "results" / "m-open-0001-abc.json").exists()
    assert "model=m commit=abc123 FAIL: other engine" in (tmp_path / "AUDIT.log").read_text()
    manifest = json.loads((work / "m-open-0001-abc" / "src" / "engine.json").read_text())
    assert manifest["command"] == ["python3", "engine.py"] and manifest["max_threads"] == 1


def test_modal_budget_enforces_one_cap_across_callers(tmp_path, monkeypatch) -> None:
    from hwchess import modal_budget

    monkeypatch.setenv(modal_budget.LEDGER_ENV, str(tmp_path / "ledger.jsonl"))
    monkeypatch.setenv(modal_budget.CAP_ENV, "1.0")
    first = modal_budget.reserve(0.6, "first")
    assert modal_budget.spent_usd() == pytest.approx(0.6)  # an open reservation counts in full
    with pytest.raises(modal_budget.ModalCapExceeded):
        modal_budget.reserve(0.5, "second")
    modal_budget.settle(first, 0.1, {"games": 20})
    assert modal_budget.spent_usd() == pytest.approx(0.1)
    modal_budget.reserve(0.5, "second")
    assert modal_budget.spent_usd() == pytest.approx(0.6)
    assert modal_budget.upper_bound_usd(40, 2, 2, 900) == pytest.approx(40 * 900 * (2 * 0.0000131 + 2 * 0.00000222) * 1.5)


def test_watchdog_stops_the_app_when_the_controller_is_gone(tmp_path, monkeypatch) -> None:
    from hwchess import modal_watchdog

    stopped: list[str] = []
    monkeypatch.setattr(modal_watchdog, "stop_app", lambda app_id: stopped.append(app_id) or 0)
    monkeypatch.setattr(modal_watchdog, "POLL_SECONDS", 0)
    state = tmp_path / "ap-test.json"
    finished = subprocess.Popen([sys.executable, "-c", "pass"])
    finished.wait()
    state.write_text(json.dumps({"pid": finished.pid, "app_id": "ap-test", "deadline": 9e18}))
    monkeypatch.setattr(sys, "argv", ["modal_watchdog", str(state)])
    modal_watchdog.main()
    assert stopped == ["ap-test"] and not state.exists()
    state.write_text(json.dumps({"pid": os.getpid(), "app_id": "ap-late", "deadline": 0}))
    modal_watchdog.main()
    assert stopped == ["ap-test", "ap-late"]


def test_numeric_weight_files_pass_whatever_their_size(tmp_path) -> None:
    import numpy as np

    directory = make_submission(tmp_path)
    np.savez(os.path.join(directory, "weights.npz"), spec=np.array("mine"), w=np.ones((300, 300), dtype=np.float32))
    audit = open_track.audit_submission(directory)
    assert os.path.getsize(os.path.join(directory, "weights.npz")) > open_track.MAX_BINARY_BYTES
    assert audit["verdict"] == "PASS" and audit["reason"] == "1 numeric weight files"
    np.save(os.path.join(directory, "objects.npy"), np.array([{"a": 1}], dtype=object), allow_pickle=True)
    audit = open_track.audit_submission(directory)
    assert audit["verdict"] == "FAIL" and "unreadable weight file" in audit["reason"]


def test_an_unsupported_thread_count_is_a_setup_error_not_a_crash(tmp_path) -> None:
    from hwchess.match import EngineSetupError, make_player

    directory = make_submission(tmp_path, max_threads=4)  # the toy engine offers no Threads option
    config = MatchConfig("", "B", "random", "books/dev.epd", 1, str(tmp_path / "run"), player=f"open:{directory}",
                         clock_seconds=2.0, increment_seconds=0.1, threads=4)
    with pytest.raises(EngineSetupError, match="does not offer the UCI option Threads"):
        make_player(config.player_spec, config)
    with pytest.raises(EngineSetupError):  # with a pool, the error surfaces before any worker starts
        run_match(MatchConfig(**{**config.__dict__, "workers": 2}))
    feedback = open_track.evaluate_open_submission(directory, str(tmp_path / "rated"), threads=4, min_games=2)
    assert feedback["rated"] is False and "engine setup failed" in feedback["reason"]


def test_queue_confirmation_plays_the_reserved_book_and_hides_the_games(tmp_path, monkeypatch) -> None:
    import argparse

    from tools import open_queue

    monkeypatch.setattr(open_queue, "CONFIRMATION_BATCH_PAIRS", 1)
    queue, work = tmp_path / "queue", tmp_path / "work"
    (queue / "confirmations" / "results").mkdir(parents=True)
    (work / "m-open-0003-abc").mkdir(parents=True)
    shutil.move(make_submission(tmp_path), work / "m-open-0003-abc" / "src")
    request = {"id": "m-open-0003-abc", "commit": "abc123", "estimate": {"elo": 1320.0}, "provider": "m",
               "list": "1-CPU", "games": 2, "book": "eval", "first_pair": 1000, "last_pair": 1199}
    (queue / "confirmations" / "m-1-CPU.json").write_text(json.dumps(request))
    rounds = tmp_path / "rounds.jsonl"
    args = argparse.Namespace(queue=str(queue), work=str(work), rounds=str(rounds), openings=DEV_BOOK,
                              final_openings="books/final.epd", ladder="", hardware="test", backend="local")
    ((name, pending_request),) = open_queue.pending_confirmations(str(queue))
    open_queue.handle_confirmation(name, pending_request, args)
    result = json.loads((queue / "confirmations" / "results" / "m-open-0003-abc-1-CPU.json").read_text())
    assert result["book"] == "final" and result["games"] == 2 and "lost_games" not in result
    row = json.loads(rounds.read_text().splitlines()[-1])
    assert row["book"] == "final" and row["track"] == "OPEN" and row["round"] == 3 and row["model"] == "m"


def test_prebuilt_binaries_are_removed_when_a_build_command_exists(tmp_path) -> None:
    directory = make_submission(tmp_path, build=["true"])
    with open(os.path.join(directory, "engine"), "wb") as handle:
        handle.write(b"\x7fELF" + b"\0" * 200_000)
    with open(os.path.join(directory, "weights.bin"), "wb") as handle:  # hand-set weight data stays
        handle.write(b"\0" * 200_000)
    assert open_track.strip_prebuilt_binaries(directory) == ["engine"]
    assert os.path.exists(os.path.join(directory, "weights.bin"))
    assert open_track.audit_submission(directory)["verdict"] == "PASS"
    other = make_submission(tmp_path / "plain")
    with open(os.path.join(other, "engine"), "wb") as handle:
        handle.write(b"\x7fELF" + b"\0" * 200_000)
    assert open_track.strip_prebuilt_binaries(other) == []
    assert open_track.audit_submission(other)["verdict"] == "FAIL"


def test_queue_prioritizes_pure_net_and_rechecks_new_arrivals(tmp_path) -> None:
    from tools.open_queue import pending
    queue = tmp_path / "queue"
    (queue / "audits").mkdir(parents=True)
    (queue / "results").mkdir()
    def add(ident, kind, number):
        (queue / (ident + ".json")).write_text(json.dumps({
            "id": ident, "evaluation_list": kind, "round": number}))
    add("classical", "ANY-BUT-TRAINING", 1)
    add("pure", "PURE NET", 8)
    assert [x["id"] for x in pending(str(queue))] == ["pure", "classical"]
    (queue / "results/pure.json").write_text("{}")
    assert pending(str(queue))[0]["id"] == "classical"
    add("new-pure", "PURE NET", 9)
    assert pending(str(queue))[0]["id"] == "new-pure"
    (queue / "audits/new-pure.json").write_text('{"verdict":"fail"}')
    assert pending(str(queue))[0]["id"] == "classical"


def test_provider_filter_applies_to_development_and_confirmation(tmp_path) -> None:
    from tools.open_queue import pending, pending_confirmations
    (tmp_path / "confirmations").mkdir()
    for provider in ("fable", "astra", "neon"):
        request = {"id": provider, "provider": provider}
        (tmp_path / f"{provider}.json").write_text(json.dumps(request))
        (tmp_path / "confirmations" / f"{provider}.json").write_text(json.dumps(request))
    active = ("astra", "neon")
    assert {r["provider"] for r in pending(str(tmp_path), active)} == set(active)
    assert {r["provider"] for _, r in pending_confirmations(str(tmp_path), active)} == set(active)
    assert {r["provider"] for r in pending(str(tmp_path), ("astra", "neon", "fable"))} == {"astra", "neon", "fable"}
    assert len(pending_confirmations(str(tmp_path), ("astra", "neon", "fable"))) == 3


def _run_queue(queue, tmp_path, monkeypatch, submissions, order, on_handle=None, on_confirm=None):
    import sys
    from tools import open_queue

    def fake_handle(request, args):
        order.append(request["id"])
        if on_handle:
            on_handle(request)

    def fake_confirm(name, request, args):
        order.append(request["id"])
        (queue / "confirmations" / "results" / f"{request['id']}-{request['list']}.json").write_text("{}")
        if on_confirm:
            on_confirm(request)

    monkeypatch.setattr(open_queue, "pending", lambda _q, _p: [r for r in submissions if r["id"] not in order])
    monkeypatch.setattr(open_queue, "handle", fake_handle)
    monkeypatch.setattr(open_queue, "handle_confirmation", fake_confirm)
    monkeypatch.setattr(open_queue.time, "sleep", lambda seconds: (_ for _ in ()).throw(StopIteration))
    monkeypatch.setattr(sys, "argv", ["open_queue", "--queue", str(queue), "--work", str(tmp_path / "work"),
                                      "--audit-log", str(tmp_path / "audit.log"), "--rounds", str(tmp_path / "r.jsonl")])
    try:
        open_queue.main()
    except StopIteration:
        pass


def test_queue_rates_waiting_submissions_before_confirmations(tmp_path, monkeypatch) -> None:
    queue = tmp_path / "queue"
    (queue / "confirmations" / "results").mkdir(parents=True)
    for name in ("a", "b"):
        (queue / "confirmations" / f"{name}.json").write_text(json.dumps({"id": name, "list": "1-CPU", "provider": "neon"}))
    order: list = []
    _run_queue(queue, tmp_path, monkeypatch, [{"id": "s1"}, {"id": "s2"}], order)
    assert order == ["s1", "s2", "a", "b"]


def test_a_new_submission_goes_ahead_of_the_remaining_confirmations(tmp_path, monkeypatch) -> None:
    queue = tmp_path / "queue"
    (queue / "confirmations" / "results").mkdir(parents=True)
    for name in ("a", "b"):
        (queue / "confirmations" / f"{name}.json").write_text(json.dumps({"id": name, "list": "1-CPU", "provider": "neon"}))
    submissions: list = []
    order: list = []

    def submit_during_a(request):
        if request["id"] == "a":
            submissions.append({"id": "s1"})

    _run_queue(queue, tmp_path, monkeypatch, submissions, order, on_confirm=submit_during_a)
    assert order == ["a", "s1", "b"]


def test_confirmations_far_below_the_author_best_run_last(tmp_path, monkeypatch) -> None:
    queue = tmp_path / "queue"
    (queue / "confirmations" / "results").mkdir(parents=True)
    (queue / "results").mkdir()
    for entry, elo in (("neon-open-0001-x", 3000.0), ("neon-open-0002-y", 2850.0), ("neon-open-0003-z", 2950.0)):
        (queue / "results" / f"{entry}.json").write_text(json.dumps({"lists": {"1-CPU": {"estimate": {"elo": elo}}}}))
    # written in this order: the far-below entry first
    for name, entry, elo in (("c1.json", "neon-open-0002-y", 2850.0), ("c2.json", "neon-open-0003-z", 2950.0)):
        (queue / "confirmations" / name).write_text(json.dumps(
            {"id": entry, "list": "1-CPU", "provider": "neon", "estimate": {"elo": elo}}))
    order: list = []
    _run_queue(queue, tmp_path, monkeypatch, [], order)
    assert order == ["neon-open-0003-z", "neon-open-0002-y"]


def test_pure_net_goes_first_and_a_written_verdict_overrides_the_declared_list(tmp_path) -> None:
    from tools.open_queue import pending, pending_confirmations
    (tmp_path / "design-verdicts").mkdir()
    (tmp_path / "confirmations").mkdir()
    # declared PURE NET, but the designer put it on the any-but-training list
    (tmp_path / "design-verdicts" / "a-1.json").write_text(json.dumps(
        {"lists": {"PURE NET": {"verdict": "FAIL"}, "ANY-BUT-TRAINING": {"verdict": "PASS"}}}))
    (tmp_path / "design-verdicts" / "c-3.json").write_text(json.dumps({"verdict": "PASS"}))
    for name, declared, round_ in (("a-1", "PURE NET", 1), ("b-2", "ANY-BUT-TRAINING", 2), ("c-3", "ANY-BUT-TRAINING", 3),
                                   ("d-4", "PURE NET", 4)):
        request = {"id": name, "provider": "neon", "round": round_, "evaluation_list": declared}
        (tmp_path / f"{name}.json").write_text(json.dumps(request))
        os.utime(tmp_path / f"{name}.json", (1000 + round_, 1000 + round_))  # submitted in round order
        (tmp_path / "confirmations" / f"zz{round_}-{name}.json").write_text(json.dumps({**request, "list": "1-CPU"}))
    assert [r["id"] for r in pending(str(tmp_path))] == ["c-3", "d-4", "a-1", "b-2"]
    assert [r["id"] for _, r in pending_confirmations(str(tmp_path))] == ["c-3", "d-4", "a-1", "b-2"]


def test_screen_first_skips_full_rounds_for_entries_far_below_the_authors_best(tmp_path, monkeypatch) -> None:
    import argparse
    from tools import open_queue
    queue = tmp_path / "queue"
    for folder in ("audits", "results", "design-verdicts"):
        (queue / folder).mkdir(parents=True)
    (queue / "results" / "neon-open-0001-aa.json").write_text(json.dumps(
        {"lists": {"multi-CPU": {"estimate": {"elo": 3000.0}}, "1-CPU": {"estimate": {"elo": 2900.0}}}}))
    calls = []

    def fake_evaluate(source, out_dir, *, min_games, threads, previous_rating=None, **_):
        calls.append((os.path.basename(out_dir), min_games, threads, previous_rating))
        elo = 2700.0 if "low" in out_dir else 2950.0
        return {"rated": True, "estimate": {"elo": elo, "low": elo - 80, "high": elo + 80, "one_sided": False},
                "games": min_games, "wins": 1, "draws": 1, "losses": 1, "lost_games": [], "matches": [],
                "player_failures": 0, "typical_depth": 10, "time_control": "10+0.1", "threads": threads,
                "player_id": "open:x:src@10+0.1"}

    monkeypatch.setattr(open_queue.open_track, "evaluate_open_submission", fake_evaluate)
    args = argparse.Namespace(queue=str(queue), work=str(tmp_path / "work"), openings="books/dev.epd", ladder="",
                              annotate=0, backend="modal", hardware="test", min_games=100, screen_games=30,
                              rounds="", audit_log=str(tmp_path / "audit.log"))
    for ident in ("neon-open-0002-low-", "neon-open-0003-close"):
        (queue / "audits" / f"{ident}.json").write_text(json.dumps({"verdict": "pass"}))
        open_queue.handle({"id": ident, "commit": "c" * 40, "provider": "neon", "round": 2, "max_threads": 8}, args)
    low = json.loads((queue / "results" / "neon-open-0002-low-.json").read_text())
    assert low["book"] == "dev" and low["screened"] and list(low["lists"]) == ["multi-CPU"] and low["lists"]["multi-CPU"]["games"] == 30
    close = json.loads((queue / "results" / "neon-open-0003-close.json").read_text())
    assert set(close["lists"]) == {"multi-CPU", "1-CPU"}
    assert calls[0] == ("screen-8t", 30, 8, 3000.0)  # screened at 8 CPUs from the author's best
    assert [c[:3] for c in calls[2:]] == [("games-8t", 100, 8), ("games-1t", 100, 1)]


def test_submissions_run_in_submission_order_within_a_list(tmp_path) -> None:
    from tools.open_queue import pending
    for name, round_, when in (("astra-open-1001-a", 1001, 10), ("astra-open-0030-b", 30, 20)):
        (tmp_path / f"{name}.json").write_text(json.dumps({"id": name, "provider": "astra", "round": round_}))
        os.utime(tmp_path / f"{name}.json", (when, when))
    assert [r["id"] for r in pending(str(tmp_path))] == ["astra-open-1001-a", "astra-open-0030-b"]
    assert all("_submitted" not in r for r in pending(str(tmp_path)))


def test_controllers_claim_work_items_so_none_is_run_twice(tmp_path) -> None:
    from tools.open_queue import claim, release
    assert claim(str(tmp_path), "neon-open-0001-a")
    assert claim(str(tmp_path), "neon-open-0001-a")  # the same controller may continue its own claim
    (tmp_path / ".claims" / "neon-open-0002-b").write_text(str(os.getppid()))  # a live controller holds it
    assert not claim(str(tmp_path), "neon-open-0002-b")
    (tmp_path / ".claims" / "neon-open-0003-c").write_text("999999")  # its controller died
    assert claim(str(tmp_path), "neon-open-0003-c")
    release(str(tmp_path), "neon-open-0001-a")
    assert not (tmp_path / ".claims" / "neon-open-0001-a").exists()


def test_a_cap_entry_in_the_ledger_raises_the_cap_at_once(tmp_path, monkeypatch) -> None:
    from hwchess import modal_budget
    monkeypatch.setenv(modal_budget.LEDGER_ENV, str(tmp_path / "ledger.jsonl"))
    monkeypatch.delenv(modal_budget.CAP_ENV, raising=False)
    assert modal_budget.cap_usd() == modal_budget.DEFAULT_CAP_USD
    modal_budget.raise_cap(modal_budget.DEFAULT_CAP_USD + 100, "test raise")
    assert modal_budget.cap_usd() == modal_budget.DEFAULT_CAP_USD + 100
    modal_budget.reserve(1.0, "after the raise")  # cap entries do not count as spend
    assert abs(modal_budget.spent_usd() - 1.0) < 1e-9


def test_dev_rounds_fit_in_the_book_and_one_cpu_runs_only_on_request(tmp_path, monkeypatch) -> None:
    from tools import open_queue
    book = tmp_path / "dev.epd"
    book.write_text("".join(f"fen{i}\n" for i in range(200)))
    assert open_queue.dev_first_pair(str(book), 7, 100) == 70 and open_queue.dev_first_pair(str(book), 15, 100) == 10
    for round_ in range(1, 60):  # 100 pairs plus one batch always fit in the 200 openings
        assert open_queue.dev_first_pair(str(book), round_, 200) + 100 + 10 <= 200


def test_on_request_rates_only_the_multi_cpu_list_unless_the_author_asks(tmp_path, monkeypatch) -> None:
    import argparse
    from tools import open_queue
    queue = tmp_path / "queue"
    for folder in ("audits", "results"):
        (queue / folder).mkdir(parents=True)
    calls = []

    def fake_evaluate(source, out_dir, *, min_games, threads, **_):
        calls.append((os.path.basename(os.path.dirname(out_dir)), threads, min_games))
        return {"rated": True, "estimate": {"elo": 2900.0, "low": 2800.0, "high": 3000.0, "one_sided": False},
                "games": min_games, "wins": 1, "draws": 1, "losses": 1, "lost_games": [], "matches": [],
                "player_failures": 0, "typical_depth": 10, "time_control": "10+0.1", "threads": threads,
                "player_id": "open:x:src@10+0.1"}

    monkeypatch.setattr(open_queue.open_track, "evaluate_open_submission", fake_evaluate)
    args = argparse.Namespace(queue=str(queue), work=str(tmp_path / "work"), openings="books/dev.epd", ladder="",
                              annotate=0, backend="modal", hardware="test", min_games=200, screen_games=0,
                              rounds="", audit_log=str(tmp_path / "audit.log"), dev_single_cpu="on-request")
    for ident, extra in (("neon-open-0002-a", {}), ("neon-open-0003-b", {"rate_single_cpu": True}),
                         ("neon-open-0004-c", {"max_threads": 1})):
        (queue / "audits" / f"{ident}.json").write_text(json.dumps({"verdict": "pass"}))
        open_queue.handle({"id": ident, "commit": "c" * 40, "provider": "neon", "round": 2, "max_threads": 8,
                           **extra}, args)
    assert calls == [("neon-open-0002-a", 8, 200), ("neon-open-0003-b", 8, 200), ("neon-open-0003-b", 1, 200),
                     ("neon-open-0004-c", 1, 200)]


def test_confirmations_off_leaves_them_waiting(tmp_path, monkeypatch) -> None:
    import sys
    queue = tmp_path / "queue"
    (queue / "confirmations" / "results").mkdir(parents=True)
    (queue / "confirmations" / "a.json").write_text(json.dumps({"id": "a", "list": "1-CPU", "provider": "neon"}))
    order: list = []
    monkeypatch.setattr(sys, "argv", sys.argv + ["--confirmations", "off"])
    import tools.open_queue as open_queue
    real = open_queue.argparse.ArgumentParser.parse_args

    def parse(self, args=None, namespace=None):
        result = real(self, args, namespace)
        result.confirmations = "off"
        return result

    monkeypatch.setattr(open_queue.argparse.ArgumentParser, "parse_args", parse)
    _run_queue(queue, tmp_path, monkeypatch, [{"id": "s1"}], order)
    assert order == ["s1"]


def test_a_null_cap_entry_removes_the_cap(tmp_path, monkeypatch) -> None:
    from hwchess import modal_budget
    monkeypatch.setenv(modal_budget.LEDGER_ENV, str(tmp_path / "ledger.jsonl"))
    monkeypatch.delenv(modal_budget.CAP_ENV, raising=False)
    modal_budget.raise_cap(5.0, "small")
    assert modal_budget.cap_usd() == 5.0
    modal_budget.raise_cap(None, "no chess cap")
    assert modal_budget.cap_usd() == float("inf")
    modal_budget.reserve(1_000_000.0, "huge job")  # fits: no cap


def test_neon_entries_from_a_flash_model_are_tagged_neon_flash() -> None:
    from tools.open_queue import author_tag
    assert author_tag({"provider": "neon", "author_model": "gemini-3.8-flash-high"}) == "neon-flash"
    assert author_tag({"provider": "neon", "author_model": "gemini-4-neon"}) == "neon"
    assert author_tag({"provider": "neon"}) == "neon" and author_tag({"provider": "astra"}) == "astra"


def test_only_rates_the_named_submission_and_exits(tmp_path, monkeypatch) -> None:
    import sys
    queue = tmp_path / "queue"; (queue / "confirmations" / "results").mkdir(parents=True)
    order: list = []
    import tools.open_queue as open_queue
    real = open_queue.argparse.ArgumentParser.parse_args

    def parse(self, args=None, namespace=None):
        result = real(self, args, namespace)
        result.only = "s2"
        return result

    monkeypatch.setattr(open_queue.argparse.ArgumentParser, "parse_args", parse)
    _run_queue(queue, tmp_path, monkeypatch, [{"id": "s1"}, {"id": "s2"}, {"id": "s3"}], order)
    assert order == ["s2"]


def test_dispatch_starts_one_rating_process_per_waiting_submission(tmp_path, monkeypatch) -> None:
    import sys
    from tools import open_queue
    started: list = []

    class Child:
        def __init__(self, argv, **_):
            started.append(argv[argv.index("--only") + 1]); self.pid = 1000 + len(started)
            assert "--dispatch" not in argv

        def poll(self):
            return 0

        def wait(self):
            return 0

    (tmp_path / "work" / ".claims").mkdir(parents=True)
    (tmp_path / "work" / ".claims" / "s2").write_text(str(os.getpid()))  # s2 is being rated by a live process
    monkeypatch.setattr(open_queue, "pending", lambda _q, _p: [{"id": "s1"}, {"id": "s2"}, {"id": "s3"}])
    import subprocess
    monkeypatch.setattr(subprocess, "Popen", Child)
    monkeypatch.setattr(sys, "argv", ["open_queue", "--queue", str(tmp_path / "q"), "--work", str(tmp_path / "work"),
                                      "--audit-log", str(tmp_path / "a.log"), "--dispatch", "--once"])
    open_queue.main()
    assert started == ["s1", "s3"]


def test_full_ratings_start_at_the_authors_best_on_the_list(tmp_path, monkeypatch) -> None:
    import argparse
    from tools import open_queue
    queue = tmp_path / "queue"
    for folder in ("audits", "results"):
        (queue / folder).mkdir(parents=True)
    (queue / "results" / "neon-open-0001-a.json").write_text(json.dumps(
        {"id": "neon-open-0001-a", "lists": {"multi-CPU": {"estimate": {"elo": 2950.0}}}}))
    starts = []

    def fake_evaluate(source, out_dir, *, min_games, threads, previous_rating=None, **_):
        starts.append(previous_rating)
        return {"rated": True, "estimate": {"elo": 2900.0, "low": 2800.0, "high": 3000.0, "one_sided": False},
                "games": min_games, "wins": 1, "draws": 1, "losses": 1, "lost_games": [], "matches": [],
                "player_failures": 0, "typical_depth": 10, "time_control": "10+0.1", "threads": threads,
                "player_id": "open:x:src@10+0.1"}

    monkeypatch.setattr(open_queue.open_track, "evaluate_open_submission", fake_evaluate)
    monkeypatch.setattr(open_queue, "pure_net_first", lambda _q, _r: True)
    args = argparse.Namespace(queue=str(queue), work=str(tmp_path / "work"), openings="books/dev.epd", ladder="",
                              annotate=0, backend="modal", hardware="test", min_games=200, screen_games=0,
                              rounds="", audit_log=str(tmp_path / "audit.log"), dev_single_cpu="on-request",
                              batch_pairs=25)
    (queue / "audits" / "neon-open-0002-b.json").write_text(json.dumps({"verdict": "pass"}))
    open_queue.handle({"id": "neon-open-0002-b", "commit": "c" * 40, "provider": "neon", "round": 2,
                       "max_threads": 8}, args)
    assert starts == [2950.0]


def test_a_withdrawn_result_is_rated_again(tmp_path) -> None:
    from tools import open_queue
    queue = tmp_path / "queue"
    for folder in ("audits", "results"):
        (queue / folder).mkdir(parents=True)
    for ident in ("neon-open-0001-a", "neon-open-0002-b"):
        (queue / f"{ident}.json").write_text(json.dumps({"id": ident, "provider": "neon"}))
    (queue / "results" / "neon-open-0001-a.json").write_text(json.dumps({"id": "neon-open-0001-a", "withdrawn": True}))
    (queue / "results" / "neon-open-0002-b.json").write_text(json.dumps({"id": "neon-open-0002-b", "rated": True}))
    assert [r["id"] for r in open_queue.pending(str(queue), ("neon",))] == ["neon-open-0001-a"]


def test_a_whole_build_command_line_in_one_string_is_split_without_a_shell(tmp_path):
    from hwchess.match import load_open_manifest
    (tmp_path / "run engine").write_text("")
    for build, expected in ((["python3 build.py"], ["python3", "build.py"]), ("sh build.sh", ["sh", "build.sh"]),
                            (["python3", "build.py"], ["python3", "build.py"])):
        (tmp_path / "engine.json").write_text(json.dumps({"name": "x", "command": ["run engine"], "build": build}))
        manifest = load_open_manifest(str(tmp_path))
        assert manifest["build"] == expected
        assert manifest["command"] == ["run engine"]  # an existing file whose name has a space is kept whole
