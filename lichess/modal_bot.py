"""Run the PureNet chess engine as a Lichess BOT on one Modal CPU container.

Start (the bot plays for HOURS, then finishes its current game and exits):

    LICHESS_BOT_TOKEN_FILE=path/to/token modal run --detach modal_bot.py --hours 4

Stop early:

    modal app list                    # find the running app named hwchess-release-lichess
    modal app stop <app-id> --yes

The Lichess token is read from the local file named by LICHESS_BOT_TOKEN_FILE when the run
starts and sent to the container as an ephemeral Modal Secret. It is never stored in Modal, written to the image, logged or put on a command line.
The bot plays as whichever account the token belongs to.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

import modal

APP_NAME = "hwchess-release-lichess"
LICHESS_BOT_REPO = "https://github.com/lichess-bot-devs/lichess-bot.git"
LICHESS_BOT_COMMIT = "a31b965a8eda79f3a8ec76b49ef9349fbf6c63bd"  # pinned; the end-to-end test ran against it

BOT_CPU = 8.0  # Modal physical cores (2 vCPU each); the engine searches with 8 threads
BOT_MEMORY_MIB = 2048
MAX_HOURS = 22.0  # play window + grace + build must stay within Modal's 24-hour function limit
BUILD_SECONDS = 600  # image pull + engine compile at container start
STOP_GRACE_SECONDS = 3600  # after the play window, time allowed for the current game to finish

HERE = Path(__file__).resolve().parent
REMOTE_DIR = "/opt/hwchess-lichess"
LICHESS_BOT_DIR = "/opt/lichess-bot"
ENGINE_DIR = f"{LICHESS_BOT_DIR}/engines/purenet"  # matches engine.dir in config.yml


def base_image() -> modal.Image:
    """Debian with a compiler and the pinned lichess-bot checkout and its requirements."""
    return (
        modal.Image.debian_slim(python_version="3.12")
        .apt_install("build-essential", "git")
        .run_commands(
            f"git clone {LICHESS_BOT_REPO} {LICHESS_BOT_DIR}",
            f"cd {LICHESS_BOT_DIR} && git checkout -q {LICHESS_BOT_COMMIT}",
            f"pip install -r {LICHESS_BOT_DIR}/requirements.txt",
        )
    )


def with_release_files(image: modal.Image) -> modal.Image:
    """Add this directory (engine sources, build script, config, tests) as the last layer."""
    return image.add_local_dir(HERE, REMOTE_DIR, ignore=["**/__pycache__/**", "build/**", "results/**"])


bot_image = with_release_files(base_image())
app = modal.App(APP_NAME)


def build_engine() -> None:
    """Compile the engine for this container's CPU (-march=native) where config.yml expects it."""
    subprocess.run(["sh", f"{REMOTE_DIR}/build_engine.sh", f"{REMOTE_DIR}/engine", ENGINE_DIR], check=True)
    cpu = subprocess.run(["sh", "-c", "nproc; grep -m1 -o -w -E 'avx512f|avx2' /proc/cpuinfo"], capture_output=True,
                         text=True)
    print("cpus and vector extensions:", " ".join(cpu.stdout.split()), flush=True)


@app.function(image=bot_image, cpu=BOT_CPU, memory=BOT_MEMORY_MIB,
              timeout=int(MAX_HOURS * 3600 + STOP_GRACE_SECONDS + BUILD_SECONDS), retries=0, max_containers=1,
              nonpreemptible=True)  # a preempted container drops live games on the clock
def bot(hours: float) -> int:
    """Run lichess-bot for `hours`, then stop it gracefully. Returns lichess-bot's exit code."""
    if not os.environ.get("LICHESS_BOT_TOKEN"):
        raise RuntimeError("no LICHESS_BOT_TOKEN: start the bot through the local entrypoint (modal run)")
    build_engine()
    process = subprocess.Popen([sys.executable, "lichess-bot.py", "--config", f"{REMOTE_DIR}/config.yml"],
                               cwd=LICHESS_BOT_DIR)
    try:
        return process.wait(timeout=hours * 3600)
    except subprocess.TimeoutExpired:
        print(f"Play window of {hours} h is over; finishing the current game.", flush=True)
        process.send_signal(signal.SIGINT)  # with quit_after_all_games_finish, lichess-bot finishes the game
        try:
            return process.wait(timeout=STOP_GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            process.kill()
            return process.wait()


# ---------------------------------------------------------------- end-to-end test (no Lichess account)

STOCKFISH_URL = ("https://github.com/official-stockfish/Stockfish/releases/download/sf_19/"
                 "stockfish-linux-x86-64-universal.tar.gz")  # the release the project's Elo anchors use
E2E_CPU = 16.0  # 8 engine threads per side, as in the entry's own 8-thread matches
E2E_TIMEOUT_SECONDS = 2400

test_image = with_release_files(
    base_image()
    .apt_install("curl")
    .run_commands(
        f"mkdir -p /opt/stockfish && curl -sSL {STOCKFISH_URL} | tar -xz -C /opt/stockfish",
        "binary=$(find /opt/stockfish -type f -name 'stockfish*' -size +1M | head -1)"
        " && chmod +x \"$binary\" && ln -sf \"$binary\" /usr/local/bin/stockfish",
        "echo uci | stockfish | grep -q 'Stockfish 19'",
    )
    .pip_install("pytest~=9.2")
)
selftest_app = modal.App(f"{APP_NAME}-e2e")


@selftest_app.function(image=test_image, cpu=E2E_CPU, memory=BOT_MEMORY_MIB, timeout=E2E_TIMEOUT_SECONDS, retries=0,
                       max_containers=1)
def e2e(arguments: list[str]) -> bytes:
    """Build the engine, run e2e_test.py with `arguments`, return its output directory as a tar archive."""
    import io
    import tarfile

    build_engine()
    out = "/opt/e2e-out"
    subprocess.run([sys.executable, f"{REMOTE_DIR}/e2e_test.py", "--out", out, *arguments], check=False,
                   cwd=LICHESS_BOT_DIR)
    # The controller attaches an ephemeral secret the same way `main` attaches the token.
    with open(f"{out}/secret-check.txt", "w") as handle:
        handle.write(f"ephemeral secret visible: {os.environ.get('E2E_SECRET_CHECK') == 'ok'}\n")
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        tar.add(out, arcname=".")
    return buffer.getvalue()


@app.local_entrypoint()
def main(hours: float = 4.0) -> None:
    if not 0 < hours <= MAX_HOURS:
        raise SystemExit(f"--hours must be in (0, {MAX_HOURS}]")
    if not os.environ.get("LICHESS_BOT_TOKEN_FILE"):
        raise SystemExit("set LICHESS_BOT_TOKEN_FILE to the file that holds the Lichess token")
    token_file = Path(os.environ["LICHESS_BOT_TOKEN_FILE"]).expanduser()
    token = token_file.read_text().strip() if token_file.is_file() else ""
    if not token:
        raise SystemExit(f"no Lichess token in {token_file}")
    secret = modal.Secret.from_dict({"LICHESS_BOT_TOKEN": token})  # ephemeral: lives only with this app run
    print(f"{APP_NAME}: playing for {hours} h on {BOT_CPU:g} Modal cores. "
          f"Stop early with: modal app stop {app.app_id} --yes", flush=True)
    timeout = int(hours * 3600 + STOP_GRACE_SECONDS + BUILD_SECONDS)  # bounds the bill near the requested window
    code = bot.with_options(timeout=timeout, secrets=[secret]).remote(hours)
    print(f"lichess-bot exited with code {code}")
