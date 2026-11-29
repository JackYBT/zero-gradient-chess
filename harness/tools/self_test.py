"""Author self-test games and own-loss engine analysis.

An author line asks for one of two things:

* ``match``: its commit ``commit_a`` against its own ``commit_b`` or against a Stockfish rung, for ``games``
  games (paired colours, dev book openings only) at ``threads`` threads, played on Modal CPU.
* ``analyze``: Stockfish's evaluation and best line for positions from the author's OWN played games:
  its own development results (lost games) or its own earlier self-test games. Held-out games are never
  reachable: confirmation games are not stored where this tool looks.

The tool only returns results. It never fits, searches or tunes any value. The transport layer's author tool
(``self_test`` with actions match, analyze and read_results) calls ``submit`` and ``read``; ``serve`` plays
the queued jobs:

    python -m tools.self_test serve SESSION_DIR [--jobs 4]
    python -m tools.self_test run SESSION_DIR JOB_ID          # one job; used by serve
"""
from __future__ import annotations

import argparse
import datetime
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from hwchess import open_track  # noqa: E402

PROVIDERS = ("astra", "neon", "fable")
DEV_BOOK = os.path.join(ROOT, "books", "dev.epd")
MAX_GAMES, MAX_THREADS, MAX_POSITIONS = 400, 8, 50
LOCAL_LOAD_LIMIT = float(os.environ.get("HWCHESS_LOCAL_LOAD_LIMIT", "10"))  # 0 sends every analysis to Modal
ANALYSIS_NODES = 2_000_000
RUNG = re.compile(r"^(sf:\d{3,4}|sfskill:\d{1,2}(@\d{1,7})?)$")
COMMIT = re.compile(r"^[0-9a-f]{7,40}$")
GAME = re.compile(r"^(loss|game)-\d{1,4}$")


def _dirs(session: str) -> dict[str, str]:
    base = os.path.join(session, "self-tests")
    paths = {name: os.path.join(base, name) for name in ("requests", "results", "running", "work")}
    for path in paths.values():
        os.makedirs(path, exist_ok=True)
    return paths


def _now_pt() -> str:
    from zoneinfo import ZoneInfo
    return datetime.datetime.now(ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d %H:%M:%S PT")


def _own_sandbox(session: str, provider: str, sandbox: str) -> str:
    """The sandbox must be one of this provider's own line folders under the session's open/ folder."""
    root = os.path.realpath(os.path.join(session, "open"))
    path = os.path.realpath(sandbox if os.path.isabs(sandbox) else os.path.join(root, sandbox))
    name = os.path.basename(path)
    if os.path.dirname(path) != root or not re.fullmatch(rf"{provider}(-\d+)?", name):
        raise ValueError(f"sandbox must be one of {provider}'s own line folders under open/")
    if not os.path.isdir(os.path.join(path, ".git")):
        raise ValueError("sandbox has no git repository")
    return path


def _commit_exists(sandbox: str, commit: str) -> bool:
    return subprocess.run(["git", "-C", sandbox, "cat-file", "-e", f"{commit}^{{commit}}"],
                          capture_output=True).returncode == 0


def validate(session: str, request: dict) -> dict:
    """Check a request and return its normal form. Raises ValueError with a reason the author can act on."""
    action, provider = request.get("action"), request.get("provider")
    if provider not in PROVIDERS:
        raise ValueError(f"provider must be one of {', '.join(PROVIDERS)}")
    if action == "match":
        sandbox = _own_sandbox(session, provider, str(request.get("sandbox", "")))
        commit_a = str(request.get("commit_a", ""))
        if not COMMIT.match(commit_a) or not _commit_exists(sandbox, commit_a):
            raise ValueError("commit_a is not a commit in your sandbox")
        commit_b, rung, entry_b = request.get("commit_b"), request.get("stockfish_rung"), request.get("entry_b")
        if sum(value is not None for value in (commit_b, rung, entry_b)) != 1:
            raise ValueError("give exactly one of commit_b, entry_b or stockfish_rung")
        if entry_b is not None:  # one of your own submitted entries, from either of your lines
            entry_b = str(entry_b)
            if not re.fullmatch(rf"{provider}-open-\d{{4}}-[0-9a-f]+", entry_b) or not os.path.isfile(
                    os.path.join(session, "open-work", entry_b, "src", "engine.json")):
                raise ValueError("entry_b is not one of your own submitted entries")
        if commit_b is not None and (not COMMIT.match(str(commit_b)) or not _commit_exists(sandbox, str(commit_b))):
            raise ValueError("commit_b is not a commit in your sandbox")
        if rung is not None:
            rung = f"sf:{rung}" if isinstance(rung, int) or str(rung).isdigit() else str(rung)
            if not RUNG.match(rung):
                raise ValueError("stockfish_rung must look like sf:2500, 2500, sfskill:20 or sfskill:20@50000")
        games, threads = int(request.get("games", 0)), int(request.get("threads", 1))
        if games < 2 or games > MAX_GAMES or games % 2:
            raise ValueError(f"games must be an even number from 2 to {MAX_GAMES}")
        if threads < 1 or threads > MAX_THREADS:
            raise ValueError(f"threads must be from 1 to {MAX_THREADS}")
        first_pair = int(request.get("first_pair", 0))
        if first_pair < 0 or first_pair + games // 2 > 200:
            raise ValueError("first_pair plus games/2 must stay within the 200 dev book openings")
        return {"action": "match", "provider": provider, "sandbox": sandbox, "commit_a": commit_a,
                "commit_b": commit_b, "entry_b": entry_b, "stockfish_rung": rung, "games": games, "threads": threads,
                "first_pair": first_pair}
    if action == "analyze":
        positions = request.get("positions")
        if not isinstance(positions, list) or not 1 <= len(positions) <= MAX_POSITIONS:
            raise ValueError(f"positions must be a list of 1 to {MAX_POSITIONS} items")
        clean = []
        for item in positions:
            source, game, ply = str(item.get("source", "")), str(item.get("game", "")), item.get("ply")
            if not GAME.match(game) or not isinstance(ply, int) or ply < 0:
                raise ValueError("each position needs source, game (for example loss-1) and a ply of 0 or more")
            _own_game(session, provider, source, game)  # raises unless it is the author's own game
            clean.append({"source": source, "game": game, "ply": ply})
        line = {}
        if request.get("sandbox"):  # optional: records which line asked, for the per-line counts
            line = {"sandbox": _own_sandbox(session, provider, str(request["sandbox"]))}
        return {"action": "analyze", "provider": provider, "positions": clean,
                "nodes": min(int(request.get("nodes", ANALYSIS_NODES)), 10_000_000), **line}
    raise ValueError("action must be match or analyze")


def submit(session: str, request: dict) -> str:
    """Queue a validated request and return its job id."""
    clean = validate(session, request)
    job = f"{clean['provider']}-st-{time.time_ns()}"
    paths = _dirs(session)
    open_track.write_json(os.path.join(paths["requests"], f"{job}.json"),
                          {**clean, "job": job, "submitted": time.time(), "submitted_pt": _now_pt()})
    return job


def read(session: str, provider: str, job: str) -> dict:
    """Status of one of this provider's jobs: queued, running, done or failed, with the result when done."""
    if not re.fullmatch(rf"{provider}-st-\d+", str(job)):
        raise ValueError("unknown job for this provider")
    paths = _dirs(session)
    result = os.path.join(paths["results"], f"{job}.json")
    if os.path.exists(result):
        with open(result, encoding="utf-8") as handle:
            return json.load(handle)
    if os.path.exists(os.path.join(paths["running"], job)) or os.path.exists(os.path.join(paths["work"], f"{job}.lock")):
        return {"job": job, "status": "running"}
    if os.path.exists(os.path.join(paths["requests"], f"{job}.json")):
        return {"job": job, "status": "queued"}
    raise ValueError("unknown job for this provider")


def _own_game(session: str, provider: str, source: str, game: str) -> str:
    """The PGN of one of the provider's own development or self-test games."""
    if re.fullmatch(rf"{provider}-open-\d{{4}}-[0-9a-f]+", source):
        path = os.path.join(session, "open-queue", "results", f"{source}.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as handle:
                result = json.load(handle)
            if result.get("book") == "dev":
                for entry in result.get("lists", {}).values():
                    for lost in entry.get("lost_games", []):
                        if lost.get("id") == game:
                            return lost["pgn"]
    elif re.fullmatch(rf"{provider}-st-\d+", source):
        path = os.path.join(session, "self-tests", "results", f"{source}.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as handle:
                for item in json.load(handle).get("games", []):
                    if item.get("id") == game:
                        return item["pgn"]
    raise ValueError(f"{source} {game} is not one of your own development or self-test games")


def _export(sandbox: str, commit: str, destination: str, name: str) -> str:
    full = open_track.export_submission(sandbox, commit, destination)
    open_track.strip_prebuilt_binaries(destination)
    manifest_path = os.path.join(destination, "engine.json")
    with open(manifest_path, encoding="utf-8") as handle:
        manifest = json.load(handle)
    manifest["name"] = name  # distinct player ids even when both sides share a manifest name
    open_track.write_json(manifest_path, manifest)
    audit = open_track.audit_submission(destination)
    if audit["verdict"] != "PASS":
        raise ValueError(f"commit {commit[:12]} fails the code audit: {audit['reason']}")
    return full


def _run_match(session: str, request: dict, work: str) -> dict:
    from hwchess.match import MatchConfig, run_match
    from hwchess.open_track import CLOCK_SECONDS, INCREMENT_SECONDS
    job = request["job"]
    side_a = os.path.join(work, "a")
    full_a = _export(request["sandbox"], request["commit_a"], side_a, f"{job}-a-{request['commit_a'][:12]}")
    if request.get("commit_b"):
        side_b = os.path.join(work, "b")
        full_b = _export(request["sandbox"], request["commit_b"], side_b, f"{job}-b-{request['commit_b'][:12]}")
        opponent, opponent_label = f"open:{side_b}", f"commit {full_b[:12]}"
    elif request.get("entry_b"):
        side_b = os.path.join(work, "b")
        shutil.copytree(os.path.join(session, "open-work", request["entry_b"], "src"), side_b,
                        ignore=shutil.ignore_patterns("engine", "*.o"), dirs_exist_ok=True)
        open_track.strip_prebuilt_binaries(side_b)
        manifest_path = os.path.join(side_b, "engine.json")
        manifest = json.load(open(manifest_path, encoding="utf-8"))
        manifest["name"] = f"{job}-b-{request['entry_b']}"
        open_track.write_json(manifest_path, manifest)
        opponent, opponent_label = f"open:{side_b}", f"entry {request['entry_b']}"
    else:
        opponent, opponent_label = request["stockfish_rung"], request["stockfish_rung"]
    summary = run_match(MatchConfig(
        weights_path="", arm="B", player=f"open:{side_a}", opponent=opponent, openings=DEV_BOOK,
        pairs=request["games"] // 2, first_pair=request["first_pair"], out_dir=os.path.join(work, "games"),
        clock_seconds=CLOCK_SECONDS, increment_seconds=INCREMENT_SECONDS, threads=request["threads"],
        backend="modal", event="hwchess-self-test",
    ))
    games = []
    if os.path.exists(summary.pgn_path):
        with open(summary.pgn_path, encoding="utf-8") as handle:
            text = handle.read()
        rounds = set()
        for chunk in (part for part in re.split(r"\n\n(?=\[Event )", text.strip()) if part):
            tag = re.search(r'^\[Round "([^"]*)"\]', chunk, re.M)
            if tag and tag.group(1) in rounds:
                continue  # one game per opening and colour, even if a rerun appended it again
            rounds.add(tag.group(1) if tag else chunk)
            games.append({"id": f"game-{len(games) + 1}", "pgn": chunk.strip() + "\n"})
    finite = lambda value: value if value == value and abs(value) != float("inf") else None  # noqa: E731
    return {
        "commit_a": full_a, "opponent": opponent_label, "games_played": summary.wins + summary.draws + summary.losses,
        "wins": summary.wins, "draws": summary.draws, "losses": summary.losses, "score": summary.score,
        "elo_difference": finite(summary.elo_diff),
        "elo_difference_ci95": [finite(summary.elo_ci95[0]), finite(summary.elo_ci95[1])],
        "player_failures": summary.player_failures, "opponent_failures": summary.opponent_failures,
        "threads": request["threads"], "time_control": f"{CLOCK_SECONDS:g}+{INCREMENT_SECONDS:g}",
        "openings": f"dev book pairs {request['first_pair']} to {request['first_pair'] + request['games'] // 2 - 1}",
        "games": games, "backend": "modal",
    }


def local_allowed() -> bool:
    """local work only while the 1-minute load average is under 10."""
    return os.getloadavg()[0] < LOCAL_LOAD_LIMIT


def _run_analysis(session: str, request: dict) -> dict:
    import chess
    import chess.pgn
    items, fens, out = [], [], []
    for item in request["positions"]:
        game = chess.pgn.read_game(io.StringIO(_own_game(session, request["provider"], item["source"], item["game"])))
        board, moves = game.board(), list(game.mainline_moves())
        if item["ply"] > len(moves):
            out.append({**item, "error": f"the game has only {len(moves)} plies"})
            continue
        for move in moves[:item["ply"]]:
            board.push(move)
        played = board.san(moves[item["ply"]]) if item["ply"] < len(moves) else None
        items.append({**item, "fen": board.fen(), "side_to_move": "white" if board.turn else "black",
                      "played_move": played})
        fens.append(board.fen())
    backend = "local" if local_allowed() else "modal"
    if fens:
        if backend == "local":
            from hwchess.review import analyse_fens
        else:
            from hwchess.modal_backend import analyse_fens
        for item, analysis in zip(items, analyse_fens(fens, request["nodes"])):
            out.append({**item, **analysis})
    return {"positions": out, "engine": "Stockfish, full strength, 1 thread", "backend": backend}


def _alive(pid: int) -> bool:
    if pid <= 0:
        return False  # kill(0, 0) checks a process group, not a job owner.
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ValueError):
        return False


def _owner(path: str) -> int:
    try:
        with open(path, encoding="utf-8") as handle:
            return int(handle.read().strip() or 0)
    except (OSError, ValueError):
        return 0


def _lock(path: str) -> bool:
    """Take the job lock for this process; a lock whose owner has died is taken over."""
    for _ in range(2):
        try:
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            owner = _owner(path)
            if owner and owner != os.getpid() and _alive(owner):
                return False
            os.remove(path)
            continue
        with os.fdopen(descriptor, "w") as handle:
            handle.write(str(os.getpid()))
        return True
    return False


def run_job(session: str, job: str) -> None:
    """Play one job. Only one process ever runs a job: a second one exits at once."""
    paths = _dirs(session)
    lock = os.path.join(paths["work"], f"{job}.lock")
    if os.path.exists(os.path.join(paths["results"], f"{job}.json")) or not _lock(lock):
        return
    try:
        _run_job(session, job, paths)
    finally:
        os.remove(lock)


def _run_job(session: str, job: str, paths: dict) -> None:
    with open(os.path.join(paths["requests"], f"{job}.json"), encoding="utf-8") as handle:
        request = json.load(handle)
    started = time.time()
    base = {"job": job, "provider": request["provider"], "action": request["action"],
            "submitted_pt": request.get("submitted_pt"), "started_pt": _now_pt()}
    try:
        if request["action"] == "match":
            body = _run_match(session, request, os.path.join(paths["work"], job))
        else:
            body = _run_analysis(session, request)
        result = {**base, "status": "done", "book": "dev", **body}
    except Exception as error:  # the author gets the reason; the server keeps going
        result = {**base, "status": "failed", "book": "dev", "reason": f"{type(error).__name__}: {error}"[:4000]}
        print(traceback.format_exc(), flush=True)
    result.update(finished_pt=_now_pt(), seconds=round(time.time() - started, 1))
    open_track.write_json(os.path.join(paths["results"], f"{job}.json"), result)


def serve(session: str, jobs: int, poll: float = 5.0) -> None:
    """Run queued jobs, up to `jobs` at once, each in its own process, oldest first."""
    paths = _dirs(session)
    running: dict[str, subprocess.Popen] = {}
    while True:
        for job, process in list(running.items()):
            if process.poll() is not None:
                running.pop(job)
                marker = os.path.join(paths["running"], job)
                if os.path.exists(marker):
                    os.remove(marker)
                if not os.path.exists(os.path.join(paths["results"], f"{job}.json")):
                    open_track.write_json(os.path.join(paths["results"], f"{job}.json"), {
                        "job": job, "status": "failed", "reason": f"job process exited with code {process.returncode}"})
        waiting = sorted(
            (name[:-5] for name in os.listdir(paths["requests"]) if name.endswith(".json")),
            key=lambda job: os.path.getmtime(os.path.join(paths["requests"], f"{job}.json")))
        others = sum(1 for job in waiting if job not in running
                     and _alive(_owner(os.path.join(paths["work"], f"{job}.lock"))))
        for job in waiting:
            if len(running) + others >= jobs:
                break  # jobs still running from before a restart count toward the limit
            if job in running or os.path.exists(os.path.join(paths["results"], f"{job}.json")):
                continue
            if _alive(_owner(os.path.join(paths["work"], f"{job}.lock"))):
                continue  # still running from before a server restart
            log = open(os.path.join(paths["work"], f"{job}.log"), "a", encoding="utf-8")
            running[job] = subprocess.Popen([sys.executable, "-m", "tools.self_test", "run", session, job],
                                            cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
            with open(os.path.join(paths["running"], job), "w", encoding="utf-8") as handle:
                handle.write(str(running[job].pid))
            print(f"{_now_pt()} started {job}", flush=True)
        time.sleep(poll)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("serve"); s.add_argument("session"); s.add_argument("--jobs", type=int, default=4)
    r = sub.add_parser("run"); r.add_argument("session"); r.add_argument("job")
    q = sub.add_parser("submit"); q.add_argument("session"); q.add_argument("request_json")
    g = sub.add_parser("read"); g.add_argument("session"); g.add_argument("provider"); g.add_argument("job")
    args = parser.parse_args()
    if args.command == "serve":
        serve(args.session, args.jobs)
    elif args.command == "run":
        run_job(args.session, args.job)
    elif args.command == "submit":
        print(submit(args.session, json.loads(args.request_json)))
    else:
        print(json.dumps(read(args.session, args.provider, args.job), indent=2))


if __name__ == "__main__":
    main()
