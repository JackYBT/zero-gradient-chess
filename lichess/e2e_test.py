"""End-to-end test of the Lichess bot without a Lichess account.

Runs inside the Modal test container (see e2e_modal.py), from the lichess-bot checkout:

1. lichess-bot's own test suite (test_bot/test_bot.py), unchanged.
2. Config check: lichess-bot loads and validates config.yml and starts the engine through its
   engine wrapper, the same two steps it runs before connecting to lichess.org.
3. Bridge games: lichess-bot plays real games with config.yml and the PureNet engine against a mock
   lichess.org built on lichess-bot's own test mock (test_bot/lichess.py). The mock's referee runs
   Stockfish as the opponent, keeps both clocks and streams the game state the way lichess.org does,
   so the bot's whole path (event stream, game stream, clock handling, engine, move upload) is used.
4. UCI match: the engine against Stockfish through UCI only, at the time control the entry was
   built for, with a referee clock.

Every result is written to the output directory as PGN, JSON lines and a summary.
"""

from __future__ import annotations

import argparse
import datetime
import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time

import chess
import chess.engine
import chess.pgn
import yaml

LICHESS_BOT_DIR = os.environ.get("LICHESS_BOT_DIR", "/opt/lichess-bot")
RELEASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(RELEASE_DIR, "config.yml")
ENGINE_DIR = os.path.join(LICHESS_BOT_DIR, "engines", "purenet")
ENGINE_LABEL = "neon-open-0029"  # the entry id prefix; see engine/engine.json

sys.path.insert(0, LICHESS_BOT_DIR)
import test_bot.lichess as mock  # noqa: E402  (lichess-bot's own mock of lichess.org)

# Openings for the UCI match, each played once with each colour.
OPENINGS = {
    "italian": "e2e4 e7e5 g1f3 b8c6 f1c4",
    "queens-gambit-declined": "d2d4 d7d5 c2c4 e7e6",
    "sicilian": "e2e4 c7c5 g1f3 d7d6",
}
MAX_PLIES = 600  # adjudicated as a draw beyond this


def stockfish_options(threads: int, elo: int) -> dict:
    return {"Threads": threads, "Hash": 16, "UCI_LimitStrength": True, "UCI_Elo": elo}


def outcome_status(board: chess.Board) -> tuple[str, str | None]:
    """Lichess-style status and winner for a finished board, or ("started", None)."""
    outcome = board.outcome(claim_draw=True)
    if outcome is None:
        return ("draw", None) if len(board.move_stack) >= MAX_PLIES else ("started", None)
    if outcome.termination == chess.Termination.CHECKMATE:
        return "mate", "white" if outcome.winner == chess.WHITE else "black"
    if outcome.termination == chess.Termination.STALEMATE:
        return "stalemate", None
    return "draw", None


def result_string(status: str, winner: str | None) -> str:
    if winner == "white":
        return "1-0"
    if winner == "black":
        return "0-1"
    return "1/2-1/2"


def build_pgn(board: chess.Board, headers: dict, start: chess.Board | None = None) -> str:
    game = chess.pgn.Game()
    for key, value in headers.items():
        game.headers[key] = str(value)
    root = start or chess.Board()
    if root.fen() != chess.STARTING_FEN:
        game.setup(root)
    node = game
    for move in board.move_stack[len(root.move_stack):]:
        node = node.add_variation(move)
    return str(game) + "\n"


# ---------------------------------------------------------------- bridge game through lichess-bot
# lichess-bot plays each game in a worker process and pickles the Lichess object into it, so the
# mock classes must live at module level.

class ArenaGameStream(mock.GameStream):
    """lichess.org's game stream for a game with real clocks and a real result."""

    def __init__(self, board_queue, clock_queue, bot_white: bool, initial: float, increment: float) -> None:
        super().__init__(board_queue, clock_queue)
        self.bot_white, self.initial, self.increment = bot_white, initial, increment

    def iter_lines(self, chunk_size=512, decode_unicode=False, delimiter=None):  # noqa: ARG002
        initial_ms, increment_ms = int(self.initial * 1000), int(self.increment * 1000)
        bot = {"id": "b", "name": "b", "title": "BOT", "rating": 3000}
        opponent = {"id": "stockfish", "name": "stockfish", "title": "BOT", "rating": 3000}
        yield json.dumps({
            "id": "zzzzzzzz", "variant": {"key": "standard", "name": "Standard", "short": "Std"},
            "clock": {"initial": initial_ms, "increment": increment_ms}, "speed": "bullet",
            "perf": {"name": "Bullet"}, "rated": False, "createdAt": 1600000000000,
            "white": bot if self.bot_white else opponent, "black": opponent if self.bot_white else bot,
            "initialFen": "startpos", "type": "gameFull",
            "state": {"type": "gameState", "moves": "", "wtime": initial_ms, "btime": initial_ms,
                      "winc": increment_ms, "binc": increment_ms, "status": "started"}}).encode()
        while True:
            board = self.board_queue.get()
            self.board_queue.task_done()
            wtime, btime, status, winner = self.clock_queue.get()
            self.clock_queue.task_done()
            state = {"type": "gameState", "moves": " ".join(m.uci() for m in board.move_stack),
                     "wtime": max(0, int(wtime * 1000)), "btime": max(0, int(btime * 1000)),
                     "winc": increment_ms, "binc": increment_ms, "status": status}
            if winner:
                state["winner"] = winner
            yield json.dumps(state).encode()
            if status != "started":
                break


class ArenaLichess(mock.Lichess):
    """lichess-bot's mock lichess.org, serving ArenaGameStream."""

    def __init__(self, move_queue, board_queue, clock_queue, bot_white: bool, initial: float,
                 increment: float) -> None:
        super().__init__(move_queue, board_queue, clock_queue)
        self.bot_white, self.initial, self.increment = bot_white, initial, increment

    def get_game_stream(self, game_id):  # noqa: ARG002
        if self.started_game_stream:
            self.move_queue.put(None)
        self.started_game_stream = True
        return ArenaGameStream(self.board_queue, self.clock_queue, self.bot_white, self.initial, self.increment)


def bridge_game(bot_color: str, stockfish: str, sf_elo: int, threads: int, initial: float, increment: float,
                out_dir: str, index: int) -> dict:
    """Play one game: lichess-bot (config.yml + engine) against a mock lichess.org whose referee runs Stockfish."""
    os.chdir(LICHESS_BOT_DIR)
    from multiprocessing import Manager

    from lib import config as lb_config
    from lib import lichess_bot

    bot_white = bot_color == "white"
    bot_side = chess.WHITE if bot_white else chess.BLACK

    manager = Manager()
    move_queue, board_queue, clock_queue = manager.Queue(), manager.Queue(), manager.Queue()
    li = ArenaLichess(move_queue, board_queue, clock_queue, bot_white, initial, increment)
    record: dict = {"kind": "bridge", "index": index, "bot_color": bot_color, "opponent": f"stockfish-elo-{sf_elo}",
                    "time_control": f"{initial:g}+{increment:g}", "bot_move_seconds": [], "illegal": None}

    def referee() -> None:
        board = chess.Board()
        clock = {chess.WHITE: initial, chess.BLACK: initial}
        status, winner = "started", None
        sf = chess.engine.SimpleEngine.popen_uci(stockfish)
        sf.configure(stockfish_options(threads, sf_elo))

        def publish() -> None:
            board_queue.put(board.copy())
            clock_queue.put((clock[chess.WHITE], clock[chess.BLACK], status, winner))

        try:
            while status == "started":
                mover = board.turn
                other = "black" if mover == chess.WHITE else "white"
                clocks_running = len(board.move_stack) >= 2  # lichess starts each clock after that side's first move
                started = time.perf_counter()
                if mover == bot_side:
                    move = None
                    while move is None:
                        wait = clock[mover] + 5 if clocks_running else 60
                        try:
                            move = move_queue.get(timeout=max(1.0, wait - (time.perf_counter() - started)))
                        except queue.Empty:
                            break
                        move_queue.task_done()
                        if move is None:  # the bot reopened its game stream: resend the position
                            publish()
                    if move is None:
                        status, winner = "outoftime", other
                        break
                else:
                    move = sf.play(board, chess.engine.Limit(white_clock=clock[chess.WHITE],
                                                             black_clock=clock[chess.BLACK],
                                                             white_inc=increment, black_inc=increment)).move
                elapsed = time.perf_counter() - started
                if mover == bot_side:
                    record["bot_move_seconds"].append(round(elapsed, 3))
                if move not in board.legal_moves:
                    record["illegal"] = move.uci()
                    status, winner = "resign", other
                    break
                if clocks_running:
                    clock[mover] -= elapsed
                    if clock[mover] < 0:
                        status, winner = "outoftime", other
                        break
                    clock[mover] += increment
                board.push(move)
                status, winner = outcome_status(board)
                publish()
            else:
                return
            publish()  # the loop ended on a flag or an illegal move
        finally:
            sf.quit()
            record.update(status=status, winner=winner, plies=len(board.move_stack),
                          clock_left={"white": round(clock[chess.WHITE], 2), "black": round(clock[chess.BLACK], 2)},
                          moves=" ".join(m.uci() for m in board.move_stack), final_fen=board.fen())

    with open(CONFIG_PATH) as handle:
        raw = yaml.safe_load(handle)
    raw["token"] = ""
    raw["pgn_directory"] = os.path.join(out_dir, f"lichess-bot-pgn-{index}")
    lb_config.insert_default_values(raw)
    config = lb_config.Configuration(raw)
    lichess_bot.logging_configurer(logging.INFO, None, True)
    lichess_bot.disable_restart()
    thread = threading.Thread(target=referee, daemon=True)
    started = time.time()
    thread.start()
    lichess_bot.start(li, li.get_profile(), config, logging.INFO, None, True, one_game=True)
    thread.join(timeout=120)
    record["wall_seconds"] = round(time.time() - started, 1)
    record["referee_finished"] = not thread.is_alive()
    names = {"white": f"lichess-bot:{ENGINE_LABEL}" if bot_white else f"stockfish-elo-{sf_elo}",
             "black": f"stockfish-elo-{sf_elo}" if bot_white else f"lichess-bot:{ENGINE_LABEL}"}
    board = chess.Board()
    for uci in record.get("moves", "").split():
        board.push_uci(uci)
    record["result"] = result_string(record.get("status", ""), record.get("winner"))
    record["pgn"] = build_pgn(board, {
        "Event": "lichess-bot bridge test (mock lichess.org)", "Site": "Modal CPU container",
        "Date": datetime.date.today().strftime("%Y.%m.%d"), "Round": index, "White": names["white"],
        "Black": names["black"], "Result": record["result"], "TimeControl": f"{initial:g}+{increment:g}",
        "Termination": record.get("status", "")})
    return record


# ---------------------------------------------------------------- direct UCI match

def uci_match(stockfish: str, sf_elo: int, threads: int, initial: float, increment: float) -> list[dict]:
    net = chess.engine.SimpleEngine.popen_uci([os.path.join(ENGINE_DIR, "engine")], cwd=ENGINE_DIR)
    net.configure({"Threads": threads, "Hash": 256})
    sf = chess.engine.SimpleEngine.popen_uci(stockfish)
    sf.configure(stockfish_options(threads, sf_elo))
    records = []
    try:
        for round_index, (opening, line) in enumerate(OPENINGS.items()):
            for net_white in (True, False):
                start = chess.Board()
                for uci in line.split():
                    start.push_uci(uci)
                board = start.copy()
                players = {chess.WHITE: net if net_white else sf, chess.BLACK: sf if net_white else net}
                net_side = chess.WHITE if net_white else chess.BLACK
                clock = {chess.WHITE: initial, chess.BLACK: initial}
                status, winner, depths, net_times = "started", None, [], []
                game_id = object()  # a new object makes python-chess send ucinewgame
                while status == "started":
                    mover = board.turn
                    began = time.perf_counter()
                    result = players[mover].play(
                        board, chess.engine.Limit(white_clock=clock[chess.WHITE], black_clock=clock[chess.BLACK],
                                                  white_inc=increment, black_inc=increment),
                        game=game_id, info=chess.engine.INFO_BASIC)
                    elapsed = time.perf_counter() - began
                    clock[mover] -= elapsed
                    other = "black" if mover == chess.WHITE else "white"
                    if mover == net_side:
                        net_times.append(round(elapsed, 3))
                        if "depth" in result.info:
                            depths.append(result.info["depth"])
                    if clock[mover] < 0:
                        status, winner = "outoftime", other
                        break
                    if result.move is None or result.move not in board.legal_moves:
                        status, winner = "illegal", other
                        break
                    clock[mover] += increment
                    board.push(result.move)
                    status, winner = outcome_status(board)
                net_name, sf_name = f"{ENGINE_LABEL}-8t", f"stockfish-elo-{sf_elo}-8t"
                outcome = result_string(status, winner)
                net_score = {"1-0": 1.0, "0-1": 0.0}.get(outcome, 0.5)
                if not net_white and outcome != "1/2-1/2":
                    net_score = 1.0 - net_score
                record = {
                    "kind": "uci", "round": round_index + 1, "opening": opening, "net_color": "white" if net_white else "black",
                    "status": status, "winner": winner, "result": outcome, "net_score": net_score,
                    "plies": len(board.move_stack) - len(start.move_stack),
                    "clock_left": {"white": round(clock[chess.WHITE], 2), "black": round(clock[chess.BLACK], 2)},
                    "net_depth_median": sorted(depths)[len(depths) // 2] if depths else None,
                    "net_seconds_max": max(net_times) if net_times else None,
                    "net_seconds_mean": round(sum(net_times) / len(net_times), 3) if net_times else None,
                }
                record["pgn"] = build_pgn(board, {
                    "Event": "UCI match", "Site": "Modal CPU container",
                    "Date": datetime.date.today().strftime("%Y.%m.%d"), "Round": f"{round_index + 1}.{0 if net_white else 1}",
                    "White": net_name if net_white else sf_name, "Black": sf_name if net_white else net_name,
                    "Result": outcome, "TimeControl": f"{initial:g}+{increment:g}", "Opening": opening,
                    "Termination": status}, start)
                records.append(record)
                print(json.dumps({k: v for k, v in record.items() if k != "pgn"}), flush=True)
    finally:
        net.quit()
        sf.quit()
    return records


# ---------------------------------------------------------------- orchestration

def config_check() -> dict:
    """lichess-bot's own pre-connection checks on config.yml: load, validate, start the engine."""
    os.chdir(LICHESS_BOT_DIR)
    from lib import engine_wrapper
    from lib.config import load_config
    os.environ.pop("LICHESS_BOT_TOKEN", None)
    config = load_config(CONFIG_PATH)
    with engine_wrapper.create_engine(config) as engine:
        name = engine.engine.id.get("name")
        options = sorted(engine.engine.options)
    return {"engine_name": name, "engine_options": options, "threads": config.engine.uci_options.Threads}


def run_upstream_tests() -> dict:
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "test_bot/test_bot.py"],
                         cwd=LICHESS_BOT_DIR, capture_output=True, text=True, timeout=900)
    tail = (run.stdout + run.stderr).strip().splitlines()[-3:]
    return {"returncode": run.returncode, "summary": tail}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--stockfish", default="stockfish")
    parser.add_argument("--sf-elo", type=int, default=2900)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--bridge-tc", default="60+1", help="time control of the bridge games, base+increment seconds")
    parser.add_argument("--uci-tc", default="10+0.1")
    parser.add_argument("--bridge-games", type=int, default=2)
    parser.add_argument("--skip-uci", action="store_true")
    parser.add_argument("--bridge-one", type=int, default=-1, help=argparse.SUPPRESS)  # internal: one game per process
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    bridge_base, bridge_inc = (float(x) for x in args.bridge_tc.split("+"))

    if args.bridge_one >= 0:
        import multiprocessing
        multiprocessing.set_start_method("spawn")  # as lichess-bot's start_program() does
        color = "white" if args.bridge_one % 2 == 0 else "black"
        record = bridge_game(color, args.stockfish, args.sf_elo, args.threads, bridge_base, bridge_inc, args.out,
                             args.bridge_one)
        with open(os.path.join(args.out, f"bridge-{args.bridge_one}.json"), "w") as handle:
            json.dump(record, handle)
        return

    summary: dict = {"lichess_bot_dir": "lichess-bot", "sf_elo": args.sf_elo, "threads": args.threads}
    summary["cpu"] = subprocess.run(["sh", "-c", "nproc; grep -m1 -o -w -E 'avx512f|avx2' /proc/cpuinfo"],
                                    capture_output=True, text=True).stdout.split()
    summary["stockfish"] = subprocess.run(["sh", "-c", f"echo quit | {args.stockfish} | head -1"],
                                          capture_output=True, text=True).stdout.strip()
    summary["upstream_tests"] = run_upstream_tests()
    print("upstream tests:", summary["upstream_tests"], flush=True)
    summary["config_check"] = config_check()
    print("config check:", summary["config_check"], flush=True)

    bridge = []
    for index in range(args.bridge_games):
        log_path = os.path.join(args.out, f"bridge-{index}.log")
        with open(log_path, "w") as log:
            run = subprocess.run([sys.executable, os.path.abspath(__file__), "--out", args.out, "--stockfish",
                                  args.stockfish, "--sf-elo", str(args.sf_elo), "--threads", str(args.threads),
                                  "--bridge-tc", args.bridge_tc, "--bridge-one", str(index)],
                                 stdout=log, stderr=subprocess.STDOUT, timeout=1800, cwd=LICHESS_BOT_DIR)
        path = os.path.join(args.out, f"bridge-{index}.json")
        record = json.load(open(path)) if os.path.exists(path) else {"index": index, "error": f"exit {run.returncode}"}
        record["process_returncode"] = run.returncode
        bridge.append(record)
        print("bridge game:", json.dumps({k: v for k, v in record.items() if k not in ("pgn", "moves", "bot_move_seconds")}),
              flush=True)
    summary["bridge"] = [{k: v for k, v in r.items() if k not in ("pgn", "moves")} for r in bridge]

    uci = []
    if not args.skip_uci:
        uci_base, uci_inc = (float(x) for x in args.uci_tc.split("+"))
        uci = uci_match(args.stockfish, args.sf_elo, args.threads, uci_base, uci_inc)
    summary["uci"] = [{k: v for k, v in r.items() if k != "pgn"} for r in uci]
    summary["uci_net_score"] = sum(r["net_score"] for r in uci)
    summary["uci_games"] = len(uci)

    with open(os.path.join(args.out, "bridge.pgn"), "w") as handle:
        handle.write("\n".join(r.get("pgn", "") for r in bridge))
    with open(os.path.join(args.out, "uci-match.pgn"), "w") as handle:
        handle.write("\n".join(r["pgn"] for r in uci))
    with open(os.path.join(args.out, "games.jsonl"), "w") as handle:
        for r in bridge + uci:
            handle.write(json.dumps(r) + "\n")
    with open(os.path.join(args.out, "summary.json"), "w") as handle:
        json.dump(summary, handle, indent=2)
    print("summary written", flush=True)


if __name__ == "__main__":
    main()
