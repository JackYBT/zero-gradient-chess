"""Run the end-to-end test on one Modal CPU container and save its results locally.

    python e2e_modal.py --out results/e2e-run [--bridge-games 2] [--sf-elo 2900] [--skip-uci]

No Lichess account or token is used: lichess-bot plays against a mock lichess.org inside the
container (see e2e_test.py). Cost control: the app is ephemeral and is stopped in a `finally`
block; a detached supervisor also stops it if this process dies or overruns; the script then waits
until no container of the app is left and prints an upper-bound cost from the wall time.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import tarfile
import time

import modal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import modal_bot  # noqa: E402

USD_PER_CORE_SECOND = 0.0000131  # Modal list price per physical core (CPU functions)
USD_PER_GIB_SECOND = 0.00000222  # Modal list price per GiB of memory
PROXY_VARIABLES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")


def running_containers(app_id: str) -> int:
    listing = subprocess.run([sys.executable, "-m", "modal", "container", "list", "--json"],
                             capture_output=True, text=True, timeout=120, check=True)
    return sum(1 for container in json.loads(listing.stdout or "[]") if app_id in json.dumps(container))


def stop_app(app_id: str) -> int:
    """Stop the app and wait until none of its containers is left. Returns the number still running."""
    remaining = -1
    for attempt in range(20):
        if attempt % 5 == 0:
            subprocess.run([sys.executable, "-m", "modal", "app", "stop", app_id, "--yes"], capture_output=True,
                           timeout=120, check=False)
        try:
            remaining = running_containers(app_id)
        except (subprocess.SubprocessError, json.JSONDecodeError):
            remaining = -1
        if remaining == 0:
            break
        time.sleep(6)
    return remaining


def start_supervisor(app_id: str, deadline_seconds: int) -> None:
    """Detached shell loop: stop the app when this process exits or the deadline passes."""
    script = (f"end=$(( $(date +%s) + {deadline_seconds} )); "
              f"while kill -0 {os.getpid()} 2>/dev/null && [ $(date +%s) -lt $end ]; do sleep 10; done; "
              f"'{sys.executable}' -m modal app stop {app_id} --yes >/dev/null 2>&1")
    subprocess.Popen(["sh", "-c", script], start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True, help="local directory for the results")
    parser.add_argument("--timeout", type=int, default=modal_bot.E2E_TIMEOUT_SECONDS,
                        help="container timeout in seconds")
    args, passthrough = parser.parse_known_args()
    for variable in PROXY_VARIABLES:  # the Modal client connects directly
        os.environ.pop(variable, None)
    os.makedirs(args.out, exist_ok=True)

    app_id, remaining, archive = "", -1, b""
    started = time.time()
    try:
        with modal_bot.selftest_app.run():
            app_id = modal_bot.selftest_app.app_id
            start_supervisor(app_id, args.timeout + 300)
            print(f"app {modal_bot.selftest_app.name} started; arguments {passthrough}", flush=True)
            check = modal.Secret.from_dict({"E2E_SECRET_CHECK": "ok"})  # same path as the bot's token secret
            archive = modal_bot.e2e.with_options(timeout=args.timeout, secrets=[check]).remote(passthrough)
    finally:
        if app_id:
            remaining = stop_app(app_id)
        wall = time.time() - started
        cores, memory_gib = modal_bot.E2E_CPU, modal_bot.BOT_MEMORY_MIB / 1024
        cost = {"wall_seconds": round(wall, 1), "cores": cores, "memory_gib": memory_gib,
                "usd_upper_bound": round(wall * (cores * USD_PER_CORE_SECOND + memory_gib * USD_PER_GIB_SECOND), 4),
                "rates": "Modal list price: 0.0000131 USD per core-second, 0.00000222 USD per GiB-second",
                "containers_after_stop": remaining}
        with open(os.path.join(args.out, "modal-cost.json"), "w") as handle:
            json.dump(cost, handle, indent=2)
        print(json.dumps(cost), flush=True)
    if archive:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            tar.extractall(args.out, filter="data")
        print(f"results written to {args.out}")
    if remaining != 0:
        raise SystemExit(f"{remaining} containers still running after the stop; check `modal container list`")


if __name__ == "__main__":
    main()
