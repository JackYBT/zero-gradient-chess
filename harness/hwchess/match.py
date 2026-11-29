"""Match runner: seat-swapped paired openings, PGN and JSONL logs, per-match Elo."""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import shlex
import multiprocessing
import multiprocessing.util
import os
import statistics
import sys
import time
from collections.abc import Iterator
from dataclasses import asdict, dataclass

import chess
import chess.engine
import chess.pgn

from hwchess import elo
from hwchess.anchors import GreedyMaterialPlayer, MixPlayer, RandomPlayer
from hwchess.net import Net, load_weights
from hwchess.players import Player, PolicyPlayer, SearchPlayer
from hwchess.search import SEARCH_DEPTH

STOCKFISH_COMMAND = "stockfish"
OPPONENT_NODES = 10_000
MAX_PLIES = 400
NICE_LEVEL = 10
TIME_MARGIN_SECONDS = 0.05  # allowance for harness overhead before a flag falls
HANG_GRACE_SECONDS = 2.0  # how long past its clock an engine may stay silent before it is killed
OPEN_MANIFEST = "engine.json"
GAMES_FILE, PGN_FILE, SUMMARY_FILE = "games.jsonl", "games.pgn", "summary.json"
_RESULT_STRINGS = {1.0: "1-0", 0.5: "1/2-1/2", 0.0: "0-1"}


@dataclass(frozen=True)
class MatchConfig:
    """One match between a player and an opponent.

    The player is the net in `weights_path` playing `arm`, unless `player` gives a spec.
    Specs: "net:<weights.npz>:<A|B>", "sf:<elo>", "sfskill:<level>", "uci:<path>", "random",
    "greedy", "mix:<fraction>:<spec>" (a random move with that probability, else <spec>) and
    "open:<directory>" (an OPEN-track submission with an engine.json manifest).
    Engine specs accept an "@<nodes>" suffix that overrides `opponent_nodes`.

    With `clock_seconds` above 0 the match is played on a clock (base plus increment per
    move) instead of a node limit, and engines get `threads` threads each.
    """

    weights_path: str
    arm: str  # "A" (no search) or "B" (fixed search)
    opponent: str
    openings: str
    pairs: int
    out_dir: str
    workers: int = 1
    depth: int = SEARCH_DEPTH
    opponent_nodes: int = OPPONENT_NODES
    max_plies: int = MAX_PLIES
    first_pair: int = 0
    event: str = "hwchess"
    player: str = ""
    clock_seconds: float = 0.0
    increment_seconds: float = 0.0
    threads: int = 1
    backend: str = "local"  # "local" plays in local processes, "modal" in Modal CPU containers

    @property
    def player_spec(self) -> str:
        return self.player or f"net:{self.weights_path}:{self.arm}"


@dataclass(frozen=True)
class MatchSummary:
    wins: int
    draws: int
    losses: int
    score: float
    pairs: int
    elo_diff: float
    elo_ci95: tuple[float, float]
    anchor_elo: float | None
    player_id: str
    opponent_id: str
    opponent_failures: int
    games_per_hour_per_worker: float
    wall_seconds: float
    pgn_path: str
    games_path: str
    player_failures: int = 0
    player_depth: float | None = None


class EngineSetupError(ValueError):
    """The engine does not accept the options this match needs (for example its declared thread count)."""


class EnginePlayer:
    """A UCI engine, searching a fixed number of nodes per move or playing on the game clock."""

    external = True

    def __init__(
        self, command: str | list[str], options: dict[str, object], nodes: int | None, name: str,
        cwd: str | None = None, depth: int | None = None,
    ) -> None:
        self._command, self._options, self._cwd = command, options, cwd
        self._nodes, self._depth = nodes, depth
        self._game_token = object()
        self.name = name
        self.depths: list[int] = []
        self._engine: chess.engine.SimpleEngine | None = None
        self._start()

    def _start(self) -> None:
        self._engine = chess.engine.SimpleEngine.popen_uci(self._command, cwd=self._cwd)
        problem = self._option_problem()
        if problem:
            self._kill()
            raise EngineSetupError(f"{self.name}: {problem}")
        self._engine.configure(self._options)

    def _option_problem(self) -> str:
        """Why the engine's UCI handshake does not allow the options to be set, or ""."""
        for option, value in self._options.items():
            offered = self._engine.options.get(option)
            if offered is None:
                return f"the engine does not offer the UCI option {option}"
            if offered.type == "spin" and isinstance(value, int) and not isinstance(value, bool):
                low = offered.min if offered.min is not None else value
                high = offered.max if offered.max is not None else value
                if not low <= value <= high:
                    return f"UCI option {option} accepts {low} to {high}, not {value}"
        return ""

    def choose(self, board: chess.Board, limit: chess.engine.Limit | None = None) -> chess.Move:
        """Play a move. `limit` is the game clock; a fixed node limit takes precedence."""
        if self._engine is None:
            self._start()
        timeout = None
        if self._depth is not None:  # a fixed search depth (the no-search measurements), whatever the clock
            limit, timeout = chess.engine.Limit(depth=self._depth), HANG_GRACE_SECONDS * 10
        elif self._nodes is not None or limit is None:
            limit = chess.engine.Limit(nodes=self._nodes)
        else:
            own_clock = limit.white_clock if board.turn == chess.WHITE else limit.black_clock
            timeout = (own_clock or 0.0) + HANG_GRACE_SECONDS
        play = asyncio.wait_for(
            self._engine.protocol.play(board, limit, game=self._game_token, info=chess.engine.INFO_BASIC), timeout)
        try:
            result = asyncio.run_coroutine_threadsafe(play, self._engine.protocol.loop).result()
        except (asyncio.TimeoutError, TimeoutError) as error:
            self._kill()
            raise chess.engine.EngineError(f"{self.name} sent no move within its clock") from error
        except chess.engine.EngineTerminatedError:
            self._engine = None
            raise
        if result.move is None:
            raise chess.engine.EngineError(f"{self.name} returned no move")
        if "depth" in result.info:
            self.depths.append(int(result.info["depth"]))
        return result.move

    def _kill(self) -> None:
        if self._engine is not None:
            self._engine.close()
            self._engine = None

    def new_game(self, seed: str = "") -> None:
        self._game_token = object()
        self.depths = []

    def close(self) -> None:
        if self._engine is not None:
            try:
                self._engine.quit()
            except (chess.engine.EngineError, chess.engine.EngineTerminatedError, asyncio.TimeoutError, TimeoutError):
                self._engine.close()
            self._engine = None


def _argument_list(value, directory: str):
    """An argument list from a manifest command: a string, or a one-element list holding a whole command line, is
    split with shlex (never run through a shell); a proper list, or a single existing file path, is kept as it is."""
    if isinstance(value, list) and len(value) == 1 and isinstance(value[0], str):
        if any(c.isspace() for c in value[0]) and not os.path.exists(os.path.join(directory, value[0])):
            return shlex.split(value[0])
        return value
    if isinstance(value, str):
        return [value] if os.path.exists(os.path.join(directory, value)) else shlex.split(value)
    return value


def load_open_manifest(directory: str) -> dict:
    """The validated engine.json of an OPEN-track submission."""
    with open(os.path.join(directory, OPEN_MANIFEST), encoding="utf-8") as handle:
        manifest = json.load(handle)
    for key in ("command", "build"):  # a whole command line given as one string is split the same way for everyone
        manifest[key] = _argument_list(manifest[key], directory) if key in manifest else None
        if manifest[key] is None:
            del manifest[key]
    command = manifest.get("command")
    if not isinstance(manifest.get("name"), str) or not manifest["name"]:
        raise ValueError(f"{OPEN_MANIFEST}: name must be a non-empty string")
    if not isinstance(command, list) or not command or not all(isinstance(part, str) for part in command):
        raise ValueError(f"{OPEN_MANIFEST}: command must be a non-empty list of strings")
    if "build" in manifest and not (isinstance(manifest["build"], list)
                                    and all(isinstance(part, str) for part in manifest["build"])):
        raise ValueError(f"{OPEN_MANIFEST}: build must be a list of strings")
    manifest.setdefault("max_threads", 1)
    return manifest


def _clock_label(config: MatchConfig) -> str:
    threads = f"x{config.threads}t" if config.threads > 1 else ""
    return f"{config.clock_seconds:g}+{config.increment_seconds:g}{threads}"


def _split_nodes(spec: str, default_nodes: int) -> tuple[str, int]:
    """Split an optional "@<nodes>" suffix off an engine spec."""
    head, separator, tail = spec.rpartition("@")
    if separator and tail.isdigit():
        return head, int(tail)
    return spec, default_nodes


def _split_threads(spec: str, config: MatchConfig) -> tuple[str, MatchConfig]:
    """Split an optional "/t<threads>" suffix off a Stockfish spec, for example "sf:2700/t1": that player
    uses its own thread count instead of the match's, so 8-thread and 1-thread Stockfish can be linked."""
    head, separator, tail = spec.rpartition("/t")
    if separator and tail.isdigit() and spec.partition(":")[0] in ("sf", "sfskill"):
        return head, dataclasses.replace(config, threads=int(tail))
    return spec, config


def player_id(spec: str, config: MatchConfig) -> str:
    """Stable identity of a player for rating: weights are named by hash, engines by nodes."""
    kind, _, rest = spec.partition(":")
    if kind == "net":
        path, _, arm = rest.rpartition(":")
        suffix = f":d{config.depth}" if arm == "B" else ""
        return f"net:{Net(load_weights(path)).sha256[:12]}:{arm}{suffix}"
    if kind == "mix":
        fraction, _, inner = rest.partition(":")
        return f"mix:{fraction}:{player_id(inner, config)}"
    if kind == "raw":
        return f"raw:{rest.partition(':')[0]}"
    if kind == "maia":
        return spec
    if kind in ("sf", "sfskill", "uci"):
        spec, config = _split_threads(spec, config)
        head, nodes = _split_nodes(spec, 0)
        if nodes:  # a multi-thread node-limited rung is its own player, like "sfskill:20@50000x8t"
            return f"{head}@{nodes}" + (f"x{config.threads}t" if config.threads > 1 else "")
        return f"{head}@{_clock_label(config) if config.clock_seconds else config.opponent_nodes}"
    if kind == "open":
        directory = rest.rstrip("/")
        return f"open:{load_open_manifest(directory)['name']}:{os.path.basename(directory)}@{_clock_label(config)}"
    if kind == "openstatic":  # "openstatic:<directory>": one ply on the engine's own static eval, no search
        directory = rest.rstrip("/")
        return f"open:{load_open_manifest(directory)['name']}:{os.path.basename(directory)}@static"
    if kind == "opendepth":  # "opendepth:<depth>:<directory>": an OPEN engine searching to a fixed depth, one thread
        depth, _, directory = rest.partition(":")
        directory = directory.rstrip("/")
        return f"open:{load_open_manifest(directory)['name']}:{os.path.basename(directory)}@d{int(depth)}"
    return spec


def anchor_label(identity: str) -> float | None:
    """The labelled rating of a player, when it has one (Stockfish UCI_Elo levels)."""
    kind, _, rest = identity.partition(":")
    return float(rest.partition("@")[0]) if kind == "sf" else None


def opponent_anchor_elo(spec: str) -> float | None:
    """Labelled rating of an opponent spec (kept for callers written against the first version)."""
    return anchor_label(spec)


def make_player(spec: str, config: MatchConfig) -> Player:
    kind, _, rest = spec.partition(":")
    name = player_id(spec, config)
    if kind == "net":
        path, _, arm = rest.rpartition(":")
        net = Net(load_weights(path))
        if arm == "A":
            return PolicyPlayer(net, name=name)
        if arm == "B":
            return SearchPlayer(net, config.depth, name=name)
        raise ValueError(f"arm must be 'A' or 'B', got {arm!r}")
    if kind == "random":
        return RandomPlayer(name)
    if kind == "greedy":
        return GreedyMaterialPlayer(name)
    if kind == "mix":
        fraction, _, inner = rest.partition(":")
        return MixPlayer(make_player(inner, config), float(fraction), name)
    if kind in ("sf", "sfskill", "uci"):
        spec, config = _split_threads(spec, config)
        head, explicit_nodes = _split_nodes(spec, 0)
        # A node limit applies unless the match is on a clock; an explicit "@nodes" always applies.
        nodes = explicit_nodes or (None if config.clock_seconds else config.opponent_nodes)
        value = head.partition(":")[2]
        if kind == "sf":
            options = {"Threads": config.threads, "Hash": 16, "UCI_LimitStrength": True, "UCI_Elo": int(value)}
            return EnginePlayer(STOCKFISH_COMMAND, options, nodes, name)
        if kind == "sfskill":
            options = {"Threads": config.threads, "Hash": 16, "UCI_LimitStrength": False,
                       "Skill Level": int(value)}
            return EnginePlayer(STOCKFISH_COMMAND, options, nodes, name)
        return EnginePlayer(value, {}, nodes, name)
    if kind == "open":
        if not config.clock_seconds:
            raise ValueError("an OPEN-track engine needs a clock: set clock_seconds")
        directory = os.path.abspath(rest)
        manifest = load_open_manifest(directory)
        if config.threads > manifest["max_threads"]:
            raise ValueError(f"{manifest['name']} supports {manifest['max_threads']} threads, not {config.threads}")
        options = {"Threads": config.threads} if manifest["max_threads"] > 1 else {}
        command = list(manifest["command"])
        if command[0] in ("python", "python3"):  # Python engines run in the harness interpreter
            command[0] = sys.executable
        return EnginePlayer(command, options, None, name, cwd=directory)
    if kind == "openstatic":
        from hwchess.static_player import StaticEvalPlayer

        directory = os.path.abspath(rest)
        command = list(load_open_manifest(directory)["command"])
        if command[0] in ("python", "python3"):
            command[0] = sys.executable
        return StaticEvalPlayer(command, name, cwd=directory)
    if kind == "opendepth":
        depth, _, directory = rest.partition(":")
        directory = os.path.abspath(directory)
        command = list(load_open_manifest(directory)["command"])
        if command[0] in ("python", "python3"):
            command[0] = sys.executable
        return EnginePlayer(command, {}, None, name, cwd=directory, depth=int(depth))
    if kind == "maia":  # "maia:<level>": lc0 with the public Maia weights, one node per move, via a `maia-<level>` command
        if not rest.isdigit():
            raise ValueError(f"a Maia player is maia:<level>, got {spec!r}")
        return EnginePlayer([f"maia-{rest}"], {}, 1, name)
    if kind == "raw":  # the language model itself choosing each move: "raw:<model>:<private log folder>"
        from transport.raw_play import RawSubscriptionPlayer  # needs the authors' model transports

        provider, _, directory = rest.partition(":")
        if not directory:
            raise ValueError("a raw player needs a log folder: raw:<model>[@<effort>]:<folder>")
        provider, _, effort = provider.partition("@")  # "neon@low": the model's reasoning effort, default high
        player = RawSubscriptionPlayer(provider, os.path.join(directory, f"worker-{os.getpid()}"),
                                       **({"effort": effort} if effort else {}))
        player.name = name
        return player
    raise ValueError(f"unknown player spec {spec!r}")


def load_openings(path: str) -> list[tuple[str, str]]:
    """(id, FEN) for every line of an EPD file."""
    openings: list[tuple[str, str]] = []
    with open(path, encoding="utf-8") as handle:
        for line_number, line in enumerate(handle):
            if not line.strip():
                continue
            board, operations = chess.Board.from_epd(line.strip())
            openings.append((str(operations.get("id", f"line{line_number}")), board.fen()))
    return openings


def _rule_termination(board: chess.Board) -> tuple[float, str] | None:
    """(White's score, reason) when the rules end the game, else None."""
    if board.is_checkmate():
        return (0.0 if board.turn == chess.WHITE else 1.0), "checkmate"
    if board.is_stalemate():
        return 0.5, "stalemate"
    if board.is_insufficient_material():
        return 0.5, "insufficient material"
    if board.is_repetition(3):
        return 0.5, "threefold repetition"
    if board.halfmove_clock >= 100:
        return 0.5, "fifty-move rule"
    return None


def _median_depth(player: Player) -> float | None:
    depths = getattr(player, "depths", None)
    return float(statistics.median(depths)) if depths else None


def play_game(
    white: Player, black: Player, fen: str, max_plies: int, engine_side: bool | None = None,
    clock: tuple[float, float] | None = None,
) -> dict:
    """Play one game. A failure by an external engine is scored as that engine's loss.

    `clock` is (base seconds, increment seconds) for both sides; without it each player
    uses its own fixed limit. On a clock, running out of time loses for any player, except
    one whose `clock_exempt` attribute is true: its thinking time is recorded but not debited.
    Any other exception (for example a blocked model transport) stops the match unscored.
    `engine_side` is accepted for callers written against the first version and is unused:
    each player's own `external` flag decides.
    """
    board = chess.Board(fen)
    seconds = {chess.WHITE: 0.0, chess.BLACK: 0.0}
    remaining = {chess.WHITE: clock[0], chess.BLACK: clock[0]} if clock else None
    failure: str | None = None
    while True:
        ended = _rule_termination(board)
        if ended:
            white_score, termination = ended
            break
        if len(board.move_stack) >= max_plies:
            white_score, termination = 0.5, "max plies"
            break
        mover = board.turn
        player = white if mover == chess.WHITE else black
        external = getattr(player, "external", False)
        started = time.perf_counter()
        try:
            if remaining is None:
                move = player.choose(board)
            elif external:
                move = player.choose(board, chess.engine.Limit(
                    white_clock=max(remaining[chess.WHITE], 0.001), black_clock=max(remaining[chess.BLACK], 0.001),
                    white_inc=clock[1], black_inc=clock[1]))
            else:
                move = player.choose(board)
        except (chess.engine.EngineError, chess.engine.EngineTerminatedError) as error:
            if not external:
                raise
            failure = f"engine failure: {error}"
        else:
            if move not in board.legal_moves:
                if not external:
                    raise RuntimeError(f"{player.name} produced illegal move {move} in {board.fen()}")
                failure = f"illegal move {move}"
        elapsed = time.perf_counter() - started
        seconds[mover] += elapsed
        if remaining is not None and failure is None and not getattr(player, "clock_exempt", False):
            remaining[mover] -= elapsed
            if remaining[mover] < -TIME_MARGIN_SECONDS:
                failure = "time forfeit"
            remaining[mover] += clock[1]
        if failure:
            white_score, termination = (0.0 if mover == chess.WHITE else 1.0), failure
            break
        board.push(move)
    return {
        "white_score": white_score,
        "termination": termination,
        "opponent_failure": failure is not None,
        "failed_side": None if failure is None else ("white" if white_score == 0.0 else "black"),
        "plies": len(board.move_stack),
        "white_seconds": round(seconds[chess.WHITE], 3),
        "black_seconds": round(seconds[chess.BLACK], 3),
        "white_depth": _median_depth(white),
        "black_depth": _median_depth(black),
        "moves": [move.uci() for move in board.move_stack],
    }


def _pgn(record: dict, config: MatchConfig) -> str:
    board = chess.Board(record["fen"])
    for uci in record["moves"]:
        board.push_uci(uci)
    game = chess.pgn.Game.from_board(board)
    game.headers["Event"] = config.event
    game.headers["Site"] = "local"
    game.headers["Date"] = record["date"]
    game.headers["Round"] = f"{record['pair'] + 1}.{1 if record['net_is_white'] else 2}"
    game.headers["White"] = record["white"]
    game.headers["Black"] = record["black"]
    game.headers["Result"] = _RESULT_STRINGS[record["white_score"]]
    game.headers["PlyCount"] = str(record["plies"])
    game.headers["Termination"] = record["termination"]
    if config.clock_seconds:
        game.headers["TimeControl"] = f"{config.clock_seconds:g}+{config.increment_seconds:g}"
    game.headers["Opening"] = record["opening"]
    game.headers["Pair"] = str(record["pair"])
    if record["weights_sha256"]:
        game.headers["WeightsSha256"] = record["weights_sha256"]
    return str(game) + "\n\n"


_worker: dict = {}


def _worker_start(config: MatchConfig, register_finalizers: bool = True,
                  parent_pid: int | None = None) -> None:
    if parent_pid is not None:
        from hwchess.process_lifetime import guard_worker_parent

        guard_worker_parent(parent_pid)
    if os.getpriority(os.PRIO_PROCESS, 0) < NICE_LEVEL:
        os.setpriority(os.PRIO_PROCESS, 0, NICE_LEVEL)
    _worker["config"] = config
    _worker["net"] = make_player(config.player_spec, config)
    _worker["opponent"] = make_player(config.opponent, config)
    _worker["sha256"] = "" if config.player else Net(load_weights(config.weights_path)).sha256
    if register_finalizers:  # pool workers close their engines when the process exits
        for player in (_worker["net"], _worker["opponent"]):
            multiprocessing.util.Finalize(None, player.close, exitpriority=10)


def _worker_game(task: tuple[int, str, str, bool]) -> dict:
    pair, opening_id, fen, net_is_white = task
    config: MatchConfig = _worker["config"]
    net, opponent = _worker["net"], _worker["opponent"]
    white, black = (net, opponent) if net_is_white else (opponent, net)
    seat = "white" if net_is_white else "black"
    net.new_game(f"{opening_id}|{seat}|player")
    opponent.new_game(f"{opening_id}|{seat}|opponent")
    clock = (config.clock_seconds, config.increment_seconds) if config.clock_seconds else None
    record = play_game(white, black, fen, config.max_plies, clock=clock)
    net_score = record["white_score"] if net_is_white else 1.0 - record["white_score"]
    record.update(
        pair=pair, opening=opening_id, fen=fen, net_is_white=net_is_white, net_score=net_score,
        white=white.name, black=black.name, weights_sha256=_worker["sha256"],
        date=time.strftime("%Y.%m.%d", time.gmtime()),
    )
    return record


def _read_records(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def pair_scores(records: list[dict]) -> list[float]:
    """Mean net score of each opening pair that has both of its games."""
    by_pair: dict[int, list[float]] = {}
    for record in records:
        by_pair.setdefault(record["pair"], []).append(record["net_score"])
    return [sum(scores) / 2.0 for _, scores in sorted(by_pair.items()) if len(scores) == 2]


def load_pairing(run_dir: str) -> tuple[str, str, list[float]]:
    """(player id, opponent id, per-pair mean scores of the player) of a finished match."""
    with open(os.path.join(run_dir, SUMMARY_FILE), encoding="utf-8") as handle:
        summary = json.load(handle)["summary"]
    return summary["player_id"], summary["opponent_id"], pair_scores(_read_records(summary["games_path"]))


def lost_game_pgns(run_dir: str) -> list[str]:
    """PGN text of every game the player lost in a finished match."""
    with open(os.path.join(run_dir, SUMMARY_FILE), encoding="utf-8") as handle:
        saved = json.load(handle)
    config = MatchConfig(**saved["config"])
    records = _read_records(saved["summary"]["games_path"])
    return [_pgn(record, config) for record in records if record["net_score"] == 0.0]


def _player_side(record: dict) -> str:
    return "white" if record["net_is_white"] else "black"


def summarize(records: list[dict], config: MatchConfig, wall_seconds: float, new_games: int) -> MatchSummary:
    scores = pair_scores(records)
    estimate = elo.elo_vs_anchor(scores)
    failed = [record for record in records if record.get("failed_side")]
    depths = [record[f"{_player_side(record)}_depth"] for record in records
              if record.get(f"{_player_side(record)}_depth") is not None]
    rate = new_games / wall_seconds * 3600.0 / config.workers if wall_seconds > 0 and new_games else 0.0
    return MatchSummary(
        wins=sum(record["net_score"] == 1.0 for record in records),
        draws=sum(record["net_score"] == 0.5 for record in records),
        losses=sum(record["net_score"] == 0.0 for record in records),
        score=estimate.score,
        pairs=estimate.pairs,
        elo_diff=estimate.elo,
        elo_ci95=(estimate.low, estimate.high),
        anchor_elo=anchor_label(player_id(config.opponent, config)),
        player_id=player_id(config.player_spec, config),
        opponent_id=player_id(config.opponent, config),
        opponent_failures=(sum(record["failed_side"] != _player_side(record) for record in failed)
                           + sum(record["opponent_failure"] for record in records if "failed_side" not in record)),
        player_failures=sum(record["failed_side"] == _player_side(record) for record in failed),
        player_depth=statistics.median(depths) if depths else None,
        games_per_hour_per_worker=round(rate, 1),
        wall_seconds=round(wall_seconds, 1),
        pgn_path=os.path.join(config.out_dir, PGN_FILE),
        games_path=os.path.join(config.out_dir, GAMES_FILE),
    )


def _play_tasks(config: MatchConfig, tasks: list[tuple[int, str, str, bool]]) -> Iterator[dict]:
    """Yield one record per task. A single worker plays in this process; more use a pool."""
    if config.backend == "modal":
        from hwchess import modal_backend  # imported only when used: it needs the Modal client

        yield from modal_backend.play_tasks(config, tasks)
        return
    if config.backend != "local":
        raise ValueError(f"unknown backend {config.backend!r}")
    if config.workers <= 1:
        _worker_start(config, register_finalizers=False)
        try:
            for task in tasks:
                yield _worker_game(task)
        finally:
            for player in (_worker.pop("net"), _worker.pop("opponent")):
                player.close()
        return
    # Build both players once here: a setup error must surface in this process, not inside the pool.
    for spec in (config.player_spec, config.opponent):
        make_player(spec, config).close()
    context = multiprocessing.get_context("spawn")
    with context.Pool(config.workers, initializer=_worker_start, initargs=(config, True, os.getpid())) as pool:
        yield from pool.imap_unordered(_worker_game, tasks)
        pool.close()
        pool.join()


def run_match(config: MatchConfig) -> MatchSummary:
    """Play every missing game of the match and return its summary. Reruns resume."""
    openings = load_openings(config.openings)
    selected = openings[config.first_pair:config.first_pair + config.pairs]
    if len(selected) < config.pairs:
        raise ValueError(f"{config.openings} has {len(openings)} openings; "
                         f"cannot take {config.pairs} from {config.first_pair}")
    os.makedirs(config.out_dir, exist_ok=True)
    games_path = os.path.join(config.out_dir, GAMES_FILE)
    records = _read_records(games_path)
    done = {(record["pair"], record["net_is_white"]) for record in records}
    tasks = [
        (config.first_pair + offset, opening_id, fen, net_is_white)
        for offset, (opening_id, fen) in enumerate(selected)
        for net_is_white in (True, False)
        if (config.first_pair + offset, net_is_white) not in done
    ]
    started = time.perf_counter()
    if tasks:
        with open(games_path, "a", encoding="utf-8") as games_file, \
                open(os.path.join(config.out_dir, PGN_FILE), "a", encoding="utf-8") as pgn_file:
            for record in _play_tasks(config, tasks):
                games_file.write(json.dumps(record) + "\n")
                games_file.flush()
                pgn_file.write(_pgn(record, config))
                pgn_file.flush()
                records.append(record)
    summary = summarize(records, config, time.perf_counter() - started, len(tasks))
    with open(os.path.join(config.out_dir, SUMMARY_FILE), "w", encoding="utf-8") as handle:
        json.dump({"config": asdict(config), "summary": asdict(summary)}, handle, indent=2)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", default="")
    parser.add_argument("--arm", default="B", choices=("A", "B"))
    parser.add_argument("--player", default="", help="player spec; replaces --weights and --arm")
    parser.add_argument("--opponent", required=True)
    parser.add_argument("--openings", required=True)
    parser.add_argument("--pairs", type=int, required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--depth", type=int, default=SEARCH_DEPTH)
    parser.add_argument("--opponent-nodes", type=int, default=OPPONENT_NODES)
    parser.add_argument("--max-plies", type=int, default=MAX_PLIES)
    parser.add_argument("--clock", type=float, default=0.0, help="base seconds; plays on a clock instead of nodes")
    parser.add_argument("--increment", type=float, default=0.0)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--backend", default="local", choices=("local", "modal"))
    parser.add_argument("--first-pair", type=int, default=0)
    args = parser.parse_args()
    summary = run_match(MatchConfig(
        weights_path=args.weights, arm=args.arm, opponent=args.opponent, openings=args.openings,
        pairs=args.pairs, out_dir=args.out, workers=args.workers, depth=args.depth,
        opponent_nodes=args.opponent_nodes, max_plies=args.max_plies, first_pair=args.first_pair,
        player=args.player, clock_seconds=args.clock, increment_seconds=args.increment, threads=args.threads,
        backend=args.backend,
    ))
    print(json.dumps(asdict(summary), indent=2))


if __name__ == "__main__":
    main()
