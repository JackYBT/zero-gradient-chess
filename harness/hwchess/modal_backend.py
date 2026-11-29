"""Play match games on Modal CPU containers instead of local processes.

Each game runs in its own container with dedicated cores, so clocked games are not
disturbed by other work on the local machine. The app is ephemeral: it exists only inside
one `play_tasks` call, which stops it explicitly, checks that no container is left, and
records an upper bound of the cost in the shared ledger (`hwchess/modal_budget.py`).
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
from dataclasses import asdict, replace

import modal

from hwchess import match, modal_budget, modal_watchdog

APP_NAME = "handwritten-chess-eval"
STOCKFISH_URL = ("https://github.com/official-stockfish/Stockfish/releases/download/sf_19/"
                 "stockfish-linux-x86-64-universal.tar.gz")
LC0_TAG = "v0.32.1"
MAIA_URL = "https://github.com/CSSLab/maia-chess/releases/download/v1.0/maia-{level}.pb.gz"
MAIA_LEVELS = (1100, 1500, 1900)
REMOTE_PACKAGE = "/root/hwchess"
REMOTE_JOB_ROOT = "/tmp/hwchess-jobs"
SINGLE_THREAD_CORES = 2  # the two engines alternate; the second core absorbs harness overhead
MULTI_THREAD_CORES = 16  # 8 engine threads per side; 16 so an engine that keeps helper threads busy on the opponent's move cannot take its cores
MAX_CONTAINERS = int(os.environ.get("HWCHESS_MODAL_MAX_CONTAINERS", "40"))  # the rating controllers raise it so one batch runs at once
GAME_TIMEOUT_SECONDS = 1800
BATCH_DEADLINE_SECONDS = 2400  # the watchdog stops the app after this, whatever the controller does
RESERVED_SECONDS_PER_BATCH = 900  # wall time reserved against the cap before a batch starts
WATCHDOG_DIR = os.path.join(os.path.expanduser("~"), ".hwchess", "modal-watchdog")
PROXY_VARIABLES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")
MEMORY_MIB = 2048

_PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("build-essential", "curl", "rustc", "cargo")
    .pip_install("chess==1.11.2", "numpy==2.5.5")
    .run_commands(
        f"mkdir -p /opt/stockfish && curl -sSL {STOCKFISH_URL} | tar -xz -C /opt/stockfish",
        "binary=$(find /opt/stockfish -type f -name 'stockfish*' -size +1M | head -1)"
        " && chmod +x \"$binary\" && ln -sf \"$binary\" /usr/local/bin/stockfish",
        "echo uci | stockfish | grep -q 'Stockfish 19'",
    )
    # Maia reference players: the lc0 engine with the public Maia weights, one node per move.
    .apt_install("git", "ninja-build", "libopenblas-dev", "zlib1g-dev", "pkg-config")
    .pip_install("meson==1.6.1")
    .run_commands(
        f"git clone --depth 1 -b {LC0_TAG} --recurse-submodules https://github.com/LeelaChessZero/lc0.git /opt/lc0-src",
        "cd /opt/lc0-src && ./build.sh -Dgtest=false -Dnative_arch=false && cp build/release/lc0 /usr/local/bin/lc0 && rm -rf /opt/lc0-src",
        "mkdir -p /opt/maia && " + " && ".join(
            f"curl -sSL -o /opt/maia/maia-{level}.pb.gz {MAIA_URL.format(level=level)}" for level in MAIA_LEVELS),
        *(f"echo '#!/bin/sh' > /usr/local/bin/maia-{level} && "
          f"echo 'OPENBLAS_NUM_THREADS=1 exec lc0 --weights=/opt/maia/maia-{level}.pb.gz --threads=1 --minibatch-size=1 \"$@\"'"
          f" >> /usr/local/bin/maia-{level} && chmod +x /usr/local/bin/maia-{level}" for level in MAIA_LEVELS),
        "python -c \"import chess, chess.engine; e = chess.engine.SimpleEngine.popen_uci('maia-1100'); "
        "print(e.play(chess.Board(), chess.engine.Limit(nodes=1)).move); e.quit()\"",
    )
    .add_local_dir(_PACKAGE_DIR, REMOTE_PACKAGE, ignore=["**/__pycache__/**"])
)
app = modal.App(APP_NAME, image=image, include_source=False)

_container_state: dict = {}
BUILD_TIMEOUT_SECONDS = 600


def _materialize(files: dict[str, bytes], bundles: dict[str, bytes], job: str) -> None:
    """Write the job's files and extract and build its submissions, once per container.

    The job counts as ready only once every build has succeeded. A failed build leaves no ready marker, so a
    retry in the same container builds again instead of playing with a missing engine, and the error carries
    the compiler's own output.
    """
    root = os.path.join(REMOTE_JOB_ROOT, job)
    ready = os.path.join(root, ".ready")
    if os.path.exists(ready):
        return
    if os.path.isdir(root):
        shutil.rmtree(root)
    os.makedirs(root)
    for name, data in files.items():
        with open(os.path.join(root, name), "wb") as handle:
            handle.write(data)
    for name, data in bundles.items():
        directory = os.path.join(root, name)
        os.makedirs(directory)
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            tar.extractall(directory, filter="data")
        build = match.load_open_manifest(directory).get("build")
        if build:
            run = subprocess.run(build, cwd=directory, capture_output=True, text=True, timeout=BUILD_TIMEOUT_SECONDS)
            if run.returncode != 0:
                raise RuntimeError(f"build of {name} failed with exit code {run.returncode}: "
                                   f"{(run.stderr or run.stdout)[-2000:]}")
    open(ready, "w").close()


def _play_remote(config: dict, task: list, files: dict[str, bytes], bundles: dict[str, bytes], job: str) -> dict:
    _materialize(files, bundles, job)
    if _container_state.get("job") != job:
        for name in ("net", "opponent"):
            if name in match._worker:
                match._worker.pop(name).close()
        match._worker_start(match.MatchConfig(**config), register_finalizers=False)
        _container_state["job"] = job
    started = time.perf_counter()
    record = match._worker_game(tuple(task))
    record["remote_seconds"] = round(time.perf_counter() - started, 2)
    return record


@app.function(cpu=SINGLE_THREAD_CORES, memory=MEMORY_MIB, timeout=GAME_TIMEOUT_SECONDS, retries=1,
              max_containers=MAX_CONTAINERS)
def play_single_thread(config: dict, task: list, files: dict[str, bytes], bundles: dict[str, bytes], job: str) -> dict:
    return _play_remote(config, task, files, bundles, job)


@app.function(cpu=MULTI_THREAD_CORES, memory=MEMORY_MIB, timeout=GAME_TIMEOUT_SECONDS, retries=1,
              max_containers=MAX_CONTAINERS)
def play_multi_thread(config: dict, task: list, files: dict[str, bytes], bundles: dict[str, bytes], job: str) -> dict:
    return _play_remote(config, task, files, bundles, job)


def _tar_directory(directory: str) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        tar.add(directory, arcname=".")
    return buffer.getvalue()


def _remote_spec(spec: str, job_root: str, files: dict[str, bytes], bundles: dict[str, bytes]) -> str:
    """Rewrite a player spec so that its local paths point at the job directory in the container."""
    kind, _, rest = spec.partition(":")
    if kind == "net":
        path, _, arm = rest.rpartition(":")
        name = f"weights-{len(files)}.npz"
        with open(path, "rb") as handle:
            files[name] = handle.read()
        return f"net:{job_root}/{name}:{arm}"
    if kind == "open":
        name = os.path.basename(rest.rstrip("/"))
        bundles[name] = _tar_directory(rest)
        return f"open:{job_root}/{name}"
    if kind == "openstatic":
        name = os.path.basename(rest.rstrip("/"))
        bundles[name] = _tar_directory(rest)
        return f"openstatic:{job_root}/{name}"
    if kind == "opendepth":
        depth, _, directory = rest.partition(":")
        name = os.path.basename(directory.rstrip("/"))
        bundles[name] = _tar_directory(directory)
        return f"opendepth:{depth}:{job_root}/{name}"
    if kind == "mix":
        fraction, _, inner = rest.partition(":")
        return f"mix:{fraction}:{_remote_spec(inner, job_root, files, bundles)}"
    if kind == "uci":
        raise ValueError("a local uci: engine cannot be sent to Modal; submit it as an open: directory")
    return spec


def _prepare(config: match.MatchConfig) -> tuple[dict, dict[str, bytes], dict[str, bytes], str]:
    files: dict[str, bytes] = {}
    bundles: dict[str, bytes] = {}
    with open(config.openings, "rb") as handle:
        files["openings.epd"] = handle.read()
    digest = hashlib.sha256(json.dumps(asdict(config), sort_keys=True).encode())
    placeholder = "JOBROOT"
    player = _remote_spec(config.player_spec, placeholder, files, bundles)
    opponent = _remote_spec(config.opponent, placeholder, files, bundles)
    for data in list(files.values()) + list(bundles.values()):
        digest.update(data)
    job = digest.hexdigest()[:16]
    job_root = f"{REMOTE_JOB_ROOT}/{job}"
    remote = replace(config, weights_path="", player=player.replace(placeholder, job_root),
                     opponent=opponent.replace(placeholder, job_root), openings=f"{job_root}/openings.epd",
                     out_dir=job_root, workers=1, backend="local")
    return asdict(remote), files, bundles, job


FIT_TIMEOUT_SECONDS = 3600
FIT_CHUNK_RESAMPLES = 5  # bootstrap refits per container


@app.function(cpu=1, memory=MEMORY_MIB, timeout=FIT_TIMEOUT_SECONDS, retries=1, max_containers=MAX_CONTAINERS)
def bootstrap_chunk(pairings: list, fixed: dict, point: dict, count: int, seed: int) -> dict:
    from hwchess import elo
    return elo.bootstrap_replicates([(a, b, list(scores)) for a, b, scores in pairings], fixed, point, count, seed)


def bootstrap_ratings(pairings: list, fixed: dict[str, float], resamples: int, seed: int = 0) -> dict:
    """elo.bootstrap_ratings with the refits spread over Modal containers, under the shared cap and watchdog.

    The point fit runs locally; chunk i draws its resamples from seed + i.
    """
    from hwchess import elo
    for variable in PROXY_VARIABLES:
        os.environ.pop(variable, None)
    point = elo.fit_ratings(pairings, fixed)
    chunks = [min(FIT_CHUNK_RESAMPLES, resamples - start) for start in range(0, resamples, FIT_CHUNK_RESAMPLES)]
    containers = min(len(chunks), MAX_CONTAINERS)
    memory_gib = MEMORY_MIB / 1024
    label = f"Maia fit bootstrap, {resamples} resamples"
    reservation = modal_budget.reserve(
        modal_budget.upper_bound_usd(containers, 1, memory_gib, RESERVED_SECONDS_PER_BATCH), label)
    calls = [(list(pairings), fixed, point, count, seed + index) for index, count in enumerate(chunks)]
    samples: dict[str, list[float]] = {name: [] for name in point}
    started = time.time()
    app_id, state_path, remaining = "", "", 0
    try:
        with app.run():
            app_id = app.app_id
            state_path = _start_watchdog(app_id, started + FIT_TIMEOUT_SECONDS, {
                "reservation": reservation, "containers": containers, "cores": 1,
                "memory_gib": memory_gib, "started": started, "label": label})
            for chunk in bootstrap_chunk.starmap(calls, order_outputs=False):
                for name, values in chunk.items():
                    samples[name].extend(values)
    finally:
        if app_id:
            remaining = modal_watchdog.stop_app(app_id)
        if state_path and os.path.exists(state_path):
            os.remove(state_path)
        wall = time.time() - started
        modal_budget.settle(reservation, modal_budget.upper_bound_usd(containers, 1, memory_gib, wall),
                            {"label": label, "containers": containers, "cores": 1, "wall_seconds": round(wall, 1),
                             "app_id": app_id, "containers_after": remaining})
    if remaining:
        raise RuntimeError(f"{remaining} containers of app {app_id} are still running after the stop")
    return elo.estimates_from_samples(pairings, point, samples)


ANALYSIS_TIMEOUT_SECONDS = 1800


@app.function(cpu=1, memory=MEMORY_MIB, timeout=ANALYSIS_TIMEOUT_SECONDS, retries=1, max_containers=MAX_CONTAINERS)
def analyse_chunk(fens: list, nodes: int) -> list:
    from hwchess import review
    return review.analyse_fens(fens, nodes)


def analyse_fens(fens: list[str], nodes: int) -> list[dict]:
    """review.analyse_fens on one Modal CPU container, under the shared cap and watchdog."""
    for variable in PROXY_VARIABLES:
        os.environ.pop(variable, None)
    memory_gib = MEMORY_MIB / 1024
    label = f"self-test analysis, {len(fens)} positions"
    reservation = modal_budget.reserve(modal_budget.upper_bound_usd(1, 1, memory_gib, ANALYSIS_TIMEOUT_SECONDS), label)
    started, app_id, state_path, remaining, result = time.time(), "", "", 0, []
    try:
        with app.run():
            app_id = app.app_id
            state_path = _start_watchdog(app_id, started + ANALYSIS_TIMEOUT_SECONDS, {
                "reservation": reservation, "containers": 1, "cores": 1, "memory_gib": memory_gib,
                "started": started, "label": label})
            result = analyse_chunk.remote(list(fens), nodes)
    finally:
        if app_id:
            remaining = modal_watchdog.stop_app(app_id)
        if state_path and os.path.exists(state_path):
            os.remove(state_path)
        wall = time.time() - started
        modal_budget.settle(reservation, modal_budget.upper_bound_usd(1, 1, memory_gib, wall),
                            {"label": label, "containers": 1, "cores": 1, "wall_seconds": round(wall, 1),
                             "app_id": app_id, "containers_after": remaining})
    return result


def _start_watchdog(app_id: str, deadline: float, billing: dict) -> str:
    """Start the detached watchdog that stops the app if this process dies or overruns.

    `billing` lets the watchdog settle the batch in the ledger when it is the one that stops the app.
    """
    os.makedirs(WATCHDOG_DIR, exist_ok=True)
    state_path = os.path.join(WATCHDOG_DIR, f"{app_id}.json")
    with open(state_path, "w", encoding="utf-8") as handle:
        json.dump({"pid": os.getpid(), "app_id": app_id, "deadline": deadline, **billing}, handle)
    subprocess.Popen([sys.executable, "-m", "hwchess.modal_watchdog", state_path], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     cwd=os.path.dirname(_PACKAGE_DIR))
    return state_path


def play_tasks(config: match.MatchConfig, tasks: list[tuple[int, str, str, bool]]) -> list[dict]:
    """Play every task in a Modal container and return the records.

    Cost controls: the batch is reserved against the shared cap before it starts; the app is
    stopped explicitly afterwards, also on error; a detached watchdog stops it if this
    process dies or the batch overruns; and the batch is settled at an upper-bound cost that
    covers its whole wall time on every container. A container left running raises.
    """
    for variable in PROXY_VARIABLES:  # the Modal client must connect directly
        os.environ.pop(variable, None)
    remote_config, files, bundles, job = _prepare(config)
    multi = config.threads > 1
    function = play_multi_thread if multi else play_single_thread
    cores = MULTI_THREAD_CORES if multi else SINGLE_THREAD_CORES
    containers = min(len(tasks), MAX_CONTAINERS)
    memory_gib = MEMORY_MIB / 1024
    label = f"{len(tasks)} games, {config.player_spec.split(':')[0]} vs {config.opponent}"
    reservation = modal_budget.reserve(
        modal_budget.upper_bound_usd(containers, cores, memory_gib, RESERVED_SECONDS_PER_BATCH), label)
    local_sha256 = "" if config.player else match.Net(match.load_weights(config.weights_path)).sha256
    calls = [(remote_config, list(task), files, bundles, job) for task in tasks]
    records: list[dict] = []
    started = time.time()
    app_id, state_path, remaining = "", "", 0
    try:
        with app.run():
            app_id = app.app_id
            state_path = _start_watchdog(app_id, started + BATCH_DEADLINE_SECONDS, {
                "reservation": reservation, "containers": containers, "cores": cores,
                "memory_gib": memory_gib, "started": started, "label": label})
            for record in function.starmap(calls, order_outputs=False):
                record["weights_sha256"] = local_sha256
                records.append(record)
    finally:
        if app_id:
            remaining = modal_watchdog.stop_app(app_id)
        if state_path and os.path.exists(state_path):
            os.remove(state_path)
        wall = time.time() - started
        modal_budget.settle(
            reservation, modal_budget.upper_bound_usd(containers, cores, memory_gib, wall),
            {"label": label, "games": len(records), "containers": containers, "cores": cores,
             "wall_seconds": round(wall, 1), "app_id": app_id, "containers_after": remaining})
    if remaining:
        raise RuntimeError(f"{remaining} containers of app {app_id} are still running after the stop")
    return records
