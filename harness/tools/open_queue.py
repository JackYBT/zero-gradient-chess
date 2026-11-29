"""Serve the OPEN-track submission queue: audit every request, rate the ones that pass.

Usage:
  python -m tools.open_queue --queue QUEUE_DIR --work WORK_DIR --audit-log AUDIT.log \\
      --rounds rounds.jsonl [--poll 15] [--once]

A request is QUEUE_DIR/<id>.json with its source in QUEUE_DIR/programs/<id>.tar.
For each request this writes QUEUE_DIR/audits/<id>.json, one line in the audit log, and,
when the audit passes, QUEUE_DIR/results/<id>.json with the development-book rating:
a 1-CPU list always, and with --backend modal a multi-CPU list for engines that declare
more than one thread.

A final confirmation request is QUEUE_DIR/confirmations/<name>.json, naming an entry that
was already audited and rated. It is played over 400 games on the reserved openings and the
result goes to QUEUE_DIR/confirmations/results/<id>-<list>.json, without any game record.
"""

from __future__ import annotations

import argparse
import json
import os
import time
import traceback

from hwchess import open_track
from hwchess.adaptive import AdaptiveConfig, AdaptiveResult, record_round
from hwchess.match import OPEN_MANIFEST
from hwchess.modal_budget import ModalCapExceeded

SINGLE_CPU_LIST = "1-CPU"
MULTI_CPU_LIST = "multi-CPU"
CONFIRMATION_GAMES = 400
CONFIRMATION_BATCH_PAIRS = 50


def write_manifest(source_dir: str, request: dict) -> dict:
    """Write the harness-owned engine.json from the request."""
    manifest = {
        "name": request["id"], "command": list(request["command"]), "language": request.get("language", ""),
        "search": request.get("search", ""), "depth": request.get("depth", ""),
        "evaluation_list": request.get("evaluation_list", "PURE NET"),
        "parameters": request.get("network_parameters", 0), "max_threads": request.get("max_threads", 1),
    }
    if request.get("build"):  # compiled engines are built from source before their first game
        manifest["build"] = list(request["build"])
    open_track.write_json(os.path.join(source_dir, OPEN_MANIFEST), manifest)
    return manifest


def claim(work: str, key: str) -> bool:
    """Take the work item `key` for this controller, so that several controllers can share one queue. A claim whose controller died is taken over."""
    folder = os.path.join(work, ".claims")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, key)
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            with open(path, encoding="utf-8") as handle_:
                owner = int(handle_.read().strip() or 0)
            os.kill(owner, 0)
            return owner == os.getpid()
        except (OSError, ValueError):  # the owner is gone: take the claim over
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
            return claim(work, key)
    os.write(descriptor, str(os.getpid()).encode())
    os.close(descriptor)
    return True


def release(work: str, key: str) -> None:
    try:
        os.remove(os.path.join(work, ".claims", key))
    except FileNotFoundError:
        pass


SCREEN_MARGIN = 100.0  # full rounds only for entries that screen within this of their author's best


def author_best(queue: str, request: dict, label: str) -> float | None:
    """The author's best development estimate on `label` among its earlier entries on the same list."""
    pure, prefix, best = pure_net_first(queue, request), f"{request['provider']}-open-", None
    folder = os.path.join(queue, "results")
    for name in os.listdir(folder) if os.path.isdir(folder) else []:
        entry = name[:-5]
        if not name.startswith(prefix) or not name.endswith(".json") or entry == request["id"]:
            continue
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as handle_:
                estimate = (json.load(handle_).get("lists", {}).get(label) or {}).get("estimate") or {}
        except (OSError, ValueError):
            continue
        if not isinstance(estimate.get("elo"), (int, float)) or pure_net_first(queue, {"id": entry}) != pure:
            continue
        best = estimate["elo"] if best is None else max(best, estimate["elo"])
    return best


def dev_first_pair(openings: str, round_: int, min_games: int, batch_pairs: int = 10) -> int:
    """Rotate the first development opening by round, leaving room for every pair a full rating can play."""
    with open(openings, encoding="utf-8") as handle_:
        count = sum(1 for line in handle_ if line.strip())
    span = count - (min_games // 2 + batch_pairs)  # 140 for 100 games on the 200-opening book, as before
    return (int(round_) * 10) % span if span > 0 else 0


def handle(request: dict, args: argparse.Namespace) -> None:
    ident, commit = request["id"], request["commit"]
    audit_path = os.path.join(args.queue, "audits", f"{ident}.json")
    result_path = os.path.join(args.queue, "results", f"{ident}.json")
    source_dir = os.path.join(args.work, ident, "src")
    if not os.path.exists(audit_path):
        open_track.extract_bundle(os.path.join(args.queue, "programs", f"{ident}.tar"), source_dir)
        write_manifest(source_dir, request)
        removed = open_track.strip_prebuilt_binaries(source_dir)
        audit = open_track.audit_submission(source_dir)
        note = f"prebuilt binaries removed and rebuilt from source: {', '.join(removed)}" if removed else ""
        if removed:
            audit["reason"] = f"{audit['reason']}; {note}"
        print(open_track.log_audit(args.audit_log, request["provider"], commit, audit, note=note), flush=True)
        open_track.write_json(os.path.join(args.work, ident, "audit-flags.json"), audit)
        open_track.write_json(audit_path, {"id": ident, "commit": commit, "verdict": audit["verdict"].lower(),
                                           "reason": audit["reason"]})
    with open(audit_path, encoding="utf-8") as handle_:
        if json.load(handle_)["verdict"] != "pass" or (os.path.exists(result_path) and not withdrawn(result_path)):
            return
    batch_pairs = getattr(args, "batch_pairs", 10)
    first_pair = dev_first_pair(args.openings, request.get("round", 1), args.min_games, batch_pairs)
    lists: dict[str, dict] = {}
    notes: dict[str, str] = {}
    thread_counts = {}
    if args.backend == "modal" and int(request.get("max_threads", 1)) > 1:  # multi-CPU games run on Modal only
        thread_counts[MULTI_CPU_LIST] = min(int(request["max_threads"]), open_track.MAX_THREADS)
    # 1-CPU development games only on the author's request or for a one-thread entry; every
    # confirmation still plays its own list.
    if getattr(args, "dev_single_cpu", "always") == "always" or request.get("rate_single_cpu") or not thread_counts:
        thread_counts[SINGLE_CPU_LIST] = 1  # 8 CPUs first
    # Screen first: a short match on the first list, starting at the author's best on that list.
    # An entry that screens more than SCREEN_MARGIN below that best keeps the screen as its rating and skips the
    # full rounds on both lists. Confirmations are never screened.
    label, threads = next(iter(thread_counts.items()))
    best = author_best(args.queue, request, label) if args.screen_games else None
    if best is not None:
        screen_dir = os.path.join(args.work, ident, f"screen-{threads}t")
        feedback = open_track.evaluate_open_submission(
            source_dir, screen_dir, previous_rating=best, min_games=args.screen_games, threads=threads,
            openings=args.openings, first_pair=first_pair, ladder_path=args.ladder, batch_pairs=args.screen_games // 2,
            backend=args.backend)
        elo = (feedback.get("estimate") or {}).get("elo") if feedback.get("rated") else None
        if isinstance(elo, (int, float)) and elo < best - SCREEN_MARGIN:
            entry = {key: feedback[key] for key in (
                "games", "wins", "draws", "losses", "estimate", "lost_games", "matches", "player_failures",
                "typical_depth", "time_control", "threads")}
            entry.update(hardware=args.hardware, screen=True)
            record_open_round(args, request, feedback, screen_dir, book="screen")
            note = (f"screened at {elo:.0f} on {feedback['games']} games, more than {SCREEN_MARGIN:.0f} below the "
                    f"author's best of {best:.0f} on this list; the full rounds were skipped")
            # The screen plays the development openings, so it is a development result: the author runner passes
            # only book "dev" results to the author (transport.open_rounds) and stops on anything else.
            open_track.write_json(result_path, {"id": ident, "commit": commit, "book": "dev", "screened": True,
                                                "rated": True,
                                                "lists": {label: entry}, "notes": {"screen": note},
                                                "evaluation_list": request.get("evaluation_list", "PURE NET")})
            print(f"request {ident} {note}", flush=True)
            return
    for label, threads in thread_counts.items():
        games_dir = os.path.join(args.work, ident, f"games-{threads}t")
        try:
            # Start the ladder at the author's best on this list, so a few large batches reach the entry's level
            # (with screening off this was 1320, and 100-game batches never climbed far enough).
            feedback = open_track.evaluate_open_submission(
                source_dir, games_dir, min_games=args.min_games, threads=threads, openings=args.openings,
                first_pair=first_pair, ladder_path=args.ladder, annotate_games=args.annotate, backend=args.backend,
                batch_pairs=batch_pairs, previous_rating=author_best(args.queue, request, label),
            )
        except Exception as error:  # a broken list must not hide the other list's result
            if label == SINGLE_CPU_LIST or isinstance(error, ModalCapExceeded):
                raise
            notes[label] = f"not rated: {type(error).__name__}: {error}"
            continue
        if not feedback["rated"]:
            notes[label] = f"not rated: {feedback['reason']}"
            continue
        entry = {key: feedback[key] for key in (
            "games", "wins", "draws", "losses", "estimate", "lost_games", "matches", "player_failures",
            "typical_depth", "time_control", "threads")}
        entry["hardware"] = args.hardware
        lists[label] = entry
        record_open_round(args, request, feedback, games_dir)
    open_track.write_json(result_path, {"id": ident, "commit": commit, "book": "dev", "rated": bool(lists),
                                        "lists": lists, "notes": notes,
                                        "evaluation_list": request.get("evaluation_list", "PURE NET")})


def handle_confirmation(name: str, request: dict, args: argparse.Namespace) -> None:
    """Final confirmation of a best entry: 400 games on the reserved openings. No game is shown to the author."""
    ident, label = request["id"], request["list"]
    result_path = os.path.join(args.queue, "confirmations", "results", f"{ident}-{label}.json")
    source_dir = os.path.join(args.work, ident, "src")
    if os.path.exists(result_path) or not os.path.isdir(source_dir):
        return
    threads = 1 if label == SINGLE_CPU_LIST else min(
        int(open_track.load_open_manifest(source_dir)["max_threads"]), open_track.MAX_THREADS)
    if threads > 1 and args.backend != "modal":
        return  # multi-CPU games run on Modal only
    games_dir = os.path.join(args.work, ident, f"final-{threads}t")
    feedback = open_track.evaluate_open_submission(
        source_dir, games_dir, previous_rating=(request.get("estimate") or {}).get("elo"),
        min_games=int(request.get("games", CONFIRMATION_GAMES)), threads=threads, openings=args.final_openings,
        ladder_path=args.ladder, batch_pairs=CONFIRMATION_BATCH_PAIRS, backend=args.backend,
    )
    result = {"id": ident, "commit": request["commit"], "list": label, "book": "final", "request": name,
              "rated": feedback["rated"], "hardware": args.hardware}
    if feedback["rated"]:
        result.update({key: feedback[key] for key in (
            "games", "wins", "draws", "losses", "estimate", "matches", "player_failures", "typical_depth",
            "time_control", "threads")})
        record_open_round(args, {**request, "round": request.get("round", int(ident.split("-")[2]))}, feedback,
                          games_dir, book="final")
    else:
        result["reason"] = feedback["reason"]
    open_track.write_json(result_path, result)
    print(f"confirmation {ident} {label}: {json.dumps(result.get('estimate', result.get('reason')))}", flush=True)


def confirmation_done(queue: str, request: dict) -> bool:
    return os.path.exists(os.path.join(queue, "confirmations", "results", f"{request.get('id')}-{request.get('list')}.json"))


def pending_confirmations(queue: str, providers: tuple[str, ...] | None = None) -> list[tuple[str, dict]]:
    folder = os.path.join(queue, "confirmations")
    requests = []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        path = os.path.join(folder, name)
        if name.endswith(".json") and os.path.isfile(path):
            with open(path, encoding="utf-8") as handle_:
                request = json.load(handle_)
                if providers is None or request.get('provider') in providers:
                    requests.append((name, request))
    # PURE NET confirmations first, then the order the requests were written in.
    return sorted(requests, key=lambda item: not pure_net_first(queue, item[1]))


def far_below_best(queue: str, request: dict) -> bool:
    """True for a confirmation of an entry more than SCREEN_MARGIN below its author's best on the same list."""
    elo = (request.get("estimate") or {}).get("elo")
    best = author_best(queue, request, request.get("list", ""))
    return isinstance(elo, (int, float)) and best is not None and elo < best - SCREEN_MARGIN


def confirmation_order(queue: str, confirmations: list[tuple[str, dict]]) -> list[tuple[str, dict]]:
    """Near-best confirmations first, then the rest; the PURE NET-first order is kept within each group."""
    return sorted(confirmations, key=lambda item: far_below_best(queue, item[1]))


def author_tag(request: dict) -> str:
    """The author name on the leaderboard. Neon entries written by a Gemini Flash model are tagged neon-flash, from
    the author_model field the transport records in each submission, and kept out of progress.csv."""
    provider = request["provider"]
    if provider == "neon" and "flash" in str(request.get("author_model", "")).lower():
        return "neon-flash"
    return provider


def record_open_round(args: argparse.Namespace, request: dict, feedback: dict, games_dir: str,
                      book: str = "dev") -> None:
    """Append a rated OPEN list to the leaderboard's rounds file."""
    estimate = feedback["estimate"]
    if not args.rounds or estimate["elo"] is None:
        return
    infinity = float("inf")
    result = AdaptiveResult(
        feedback["player_id"], estimate["elo"],
        (estimate["low"] if estimate["low"] is not None else -infinity,
         estimate["high"] if estimate["high"] is not None else infinity),
        feedback["games"], feedback["wins"], feedback["draws"], feedback["losses"], [], [], games_dir)
    config = AdaptiveConfig(weights_path="", arm="OPEN", openings=args.openings, out_dir=games_dir)
    row = record_round(args.rounds, author_tag(request), request.get("round", 0), config, result, book=book,
                 track="OPEN", details={
                     "parameters": request.get("network_parameters"), "search": request.get("search", ""),
                     "evaluation_list": request.get("evaluation_list", "PURE NET"),
                     "depth": feedback["typical_depth"], "threads": feedback["threads"],
                     "commit": request["commit"][:12], "one_sided": estimate["one_sided"],
                     "hardware": args.hardware, "player_failures": feedback["player_failures"]})
    try:  # the progress graph; the round itself is already recorded
        from tools import progress
        leaderboard = os.path.dirname(os.path.abspath(args.rounds))
        event = progress.round_row(row, progress.Lists(os.path.dirname(leaderboard)))
        if author_tag(request) == "neon-flash":
            event = None  # no Gemini Flash; a Flash entry stays out of the progress log
        progress.append(os.path.join(leaderboard, "progress.csv"), [event] if event else [])
    except Exception:
        print(f"progress row for {request.get('id')} not written:\n{traceback.format_exc()}", flush=True)


def pure_net_first(queue: str, request: dict) -> bool:
    """Whether a request counts as PURE NET for queue order. The
    designer's written verdict decides once it exists; before that, the author's declared list does."""
    path = os.path.join(queue, "design-verdicts", f"{request.get('id')}.json")
    if os.path.isfile(path):
        from tools.leaderboard import _verdict_outcome
        try:
            with open(path, encoding="utf-8") as handle_:
                return _verdict_outcome(json.load(handle_)) == "PASS"
        except (OSError, ValueError):
            pass
    return request.get("evaluation_list", "PURE NET") == "PURE NET"


def withdrawn(result_path: str) -> bool:
    """A result published as withdrawn (a harness error) still waits for its re-rating."""
    try:
        with open(result_path, encoding="utf-8") as handle_:
            return json.load(handle_).get("withdrawn") is True
    except (OSError, ValueError):
        return False


def pending(queue: str, providers: tuple[str, ...] | None = None) -> list[dict]:
    requests = []
    for name in sorted(os.listdir(queue)):
        path = os.path.join(queue, name)
        if name.endswith(".json") and os.path.isfile(path):
            with open(path, encoding="utf-8") as handle_:
                request = json.load(handle_)
            if providers is not None and request.get('provider') not in providers:
                continue
            audit_path = os.path.join(queue, "audits", name)
            if os.path.isfile(audit_path):
                with open(audit_path, encoding="utf-8") as audit_file:
                    if json.load(audit_file).get("verdict", "").lower() != "pass":
                        continue
            if not os.path.exists(os.path.join(queue, "results", name)) or withdrawn(os.path.join(queue, "results", name)):
                requests.append({**request, "_submitted": os.path.getmtime(path)})
    # PURE NET first, then in submission order, so a second author line (rounds from 1001) is not starved
    # behind every first-line round.
    return [{k: v for k, v in request.items() if k != "_submitted"} for request in sorted(requests, key=lambda r: (
        not pure_net_first(queue, r), r["_submitted"], r["id"]))]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--queue", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--audit-log", required=True)
    parser.add_argument("--rounds", default="")
    parser.add_argument("--openings", default="books/dev.epd")
    parser.add_argument("--final-openings", default="books/final.epd", help="reserved book for confirmations")
    parser.add_argument("--ladder", default="")
    parser.add_argument("--min-games", type=int, default=100)
    parser.add_argument("--batch-pairs", type=int, default=10,
                        help="opening pairs per development batch; more pairs play more games at once on Modal")
    parser.add_argument("--confirmations", choices=("on", "off"), default="on",
                        help="off: confirmations wait (deferred to the final evaluation pass, the coordinator 22:45 PT)")
    parser.add_argument("--dev-single-cpu", choices=("always", "on-request"), default="always",
                        help="on-request: 1-CPU development games only when the request sets rate_single_cpu")
    parser.add_argument("--annotate", type=int, default=3, help="lost games to annotate with engine commentary")
    parser.add_argument("--hardware", default="local")
    parser.add_argument("--backend", default="local", choices=("local", "modal"))
    parser.add_argument("--providers", nargs="+", choices=("astra", "neon", "fable"), default=["astra", "neon", "fable"],
                        help="Active author lanes. All three authors are enabled by default.")
    parser.add_argument("--screen-games", type=int, default=30,
                        help="games in the screening match before full rounds; 0 rates every entry in full")
    parser.add_argument("--poll", type=int, default=15)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--dispatch", action="store_true",
                        help="no queue: start one rating process per waiting submission at once")
    parser.add_argument("--only", default="", help="rate this one submission id, then exit (used by --dispatch)")
    args = parser.parse_args()
    if args.dispatch:
        return dispatch(args)
    for folder in ("audits", "results", os.path.join("confirmations", "results")):
        os.makedirs(os.path.join(args.queue, folder), exist_ok=True)
    failed: set[str] = set()
    capped: set[str] = set()
    while True:
        processed = False
        # A new submission's first rating always goes ahead of any confirmation. Each
        # controller rates one waiting submission, then reads the queue again.
        for request in pending(args.queue, tuple(args.providers)):
            if args.only and request["id"] != args.only:
                continue
            if request["id"] in failed or not claim(args.work, request["id"]):
                continue  # failed here before, or another controller is rating it
            try:
                handle(request, args)
            except ModalCapExceeded as error:  # not the submission's fault: retried once the cap allows it
                if request["id"] not in capped:
                    capped.add(request["id"])
                    print(f"request {request['id']} waits: {error}", flush=True)
                break
            except Exception:  # one bad submission must not stop the queue; the traceback is logged
                failed.add(request["id"])
                print(f"request {request['id']} failed:\n{traceback.format_exc()}", flush=True)
            finally:
                release(args.work, request["id"])
            processed = True
            break
        if not processed and args.confirmations == "on":
            # No first rating is waiting for this controller, so it runs one confirmation. Entries within
            # SCREEN_MARGIN of their author's best on the same list go first; the rest follow.
            for name, request in confirmation_order(args.queue, pending_confirmations(args.queue, tuple(args.providers))):
                key = f"confirmation:{request.get('id')}:{request.get('list')}"
                if key in failed or confirmation_done(args.queue, request):
                    continue
                claim_key = f"confirmation-{request.get('id')}-{request.get('list')}"
                if not claim(args.work, claim_key):
                    continue  # another controller is running it
                try:
                    handle_confirmation(name, request, args)
                except ModalCapExceeded as error:
                    if key not in capped:
                        capped.add(key)
                        print(f"{key} waits: {error}", flush=True)
                    break
                except Exception:
                    failed.add(key)
                    print(f"{key} failed:\n{traceback.format_exc()}", flush=True)
                finally:
                    release(args.work, claim_key)
                processed = True
                if not args.once:
                    break  # read the submissions again before the next confirmation
        if args.once or args.only:
            break
        if not processed:
            time.sleep(args.poll)


def claimed(work: str, key: str) -> bool:
    """True while a live process holds the claim for `key`."""
    try:
        with open(os.path.join(work, ".claims", key), encoding="utf-8") as handle_:
            os.kill(int(handle_.read().strip() or 0), 0)
        return True
    except (OSError, ValueError):
        return False


def dispatch(args: argparse.Namespace) -> None:
    """Start a separate `--only ID` rating process for every waiting submission as soon as it appears, so no
    submission waits for another one's rating. The claim files still prevent two processes rating one entry."""
    import subprocess
    import sys
    base = [a for a in sys.argv[1:] if a != "--dispatch"]
    children: dict[str, subprocess.Popen] = {}
    failed: set[str] = set()
    log_dir = os.path.join(args.work, ".dispatch-logs")
    os.makedirs(log_dir, exist_ok=True)
    while True:
        for ident, child in list(children.items()):
            code = child.poll()
            if code is not None:
                del children[ident]
                if code != 0:
                    failed.add(ident)
                    print(f"rating process for {ident} exited with code {code}", flush=True)
        for request in pending(args.queue, tuple(args.providers)):
            ident = request["id"]
            if ident in children or ident in failed or claimed(args.work, ident):
                continue
            with open(os.path.join(log_dir, f"{ident}.log"), "a", encoding="utf-8") as log:
                children[ident] = subprocess.Popen([sys.executable, "-m", "tools.open_queue", *base, "--only", ident],
                                                   stdout=log, stderr=subprocess.STDOUT)
            print(f"{time.strftime('%H:%M:%S')} dispatched {ident}, pid {children[ident].pid}", flush=True)
        if args.once:
            for child in children.values():
                child.wait()
            return
        time.sleep(min(args.poll, 10))

if __name__ == "__main__":
    main()
