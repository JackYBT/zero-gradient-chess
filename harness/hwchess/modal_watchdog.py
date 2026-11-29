"""Independent watchdog: stop a Modal app if its controller dies or runs past its deadline.

Usage: python -m hwchess.modal_watchdog <state file>

The controller writes a JSON state file {"pid", "app_id", "deadline", billing fields} and
deletes it when its batch has finished and the app has stopped. This process runs detached
from the controller. It exits quietly when the state file is gone; if the controller's
process is gone or the deadline passes first, it stops the app, settles the batch in the
shared ledger at its upper-bound cost, and removes the state file.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time

from hwchess import modal_budget

POLL_SECONDS = 5
STOP_ATTEMPTS = 30  # containers that were in the middle of a game can take minutes to go
STOP_RETRY_SECONDS = 10
STOP_REISSUE_EVERY = 6  # re-send `modal app stop` once a minute while containers drain


def controller_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


LISTING_CACHE = os.path.join(os.path.expanduser("~"), ".hwchess", "modal-containers.json")
LISTING_MAX_AGE_SECONDS = 20  # one shared container list for every job, not one CLI call each


def container_listing() -> list:
    """The workspace's live containers. Every process shares one cached `modal container list`, refreshed at
    most every LISTING_MAX_AGE_SECONDS under a file lock, so parallel jobs do not each start the CLI."""
    import fcntl
    os.makedirs(os.path.dirname(LISTING_CACHE), exist_ok=True)
    with open(LISTING_CACHE + ".lock", "a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            if time.time() - os.path.getmtime(LISTING_CACHE) < LISTING_MAX_AGE_SECONDS:
                with open(LISTING_CACHE, encoding="utf-8") as handle:
                    return json.load(handle)
        except (OSError, json.JSONDecodeError):
            pass
        listing = json.loads(subprocess.run([sys.executable, "-m", "modal", "container", "list", "--json"],
                                            check=True, capture_output=True, text=True, timeout=120).stdout or "[]")
        temporary = f"{LISTING_CACHE}.{os.getpid()}"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(listing, handle)
        os.replace(temporary, LISTING_CACHE)
        return listing


def running_containers(app_id: str) -> int:
    """Number of live containers of one app, from the shared cached listing."""
    return sum(1 for container in container_listing() if app_id in json.dumps(container))


def stop_app(app_id: str) -> int:
    """Stop the app and wait until none of its containers is left. Returns the number still running."""
    remaining = -1
    for attempt in range(STOP_ATTEMPTS):
        if attempt % STOP_REISSUE_EVERY == 0:  # one stop request, repeated only now and then while containers drain
            subprocess.run([sys.executable, "-m", "modal", "app", "stop", app_id], check=False, capture_output=True,
                           timeout=120)
        try:
            remaining = running_containers(app_id)
        except (subprocess.SubprocessError, json.JSONDecodeError):
            remaining = -1
        if remaining == 0:
            break
        if attempt + 1 < STOP_ATTEMPTS:
            time.sleep(STOP_RETRY_SECONDS)
    return remaining


def settle(state: dict, remaining: int) -> None:
    if "reservation" not in state:
        return
    wall = time.time() - state["started"]
    usd = modal_budget.upper_bound_usd(state["containers"], state["cores"], state["memory_gib"], wall)
    modal_budget.settle(state["reservation"], usd, {
        "label": state.get("label", ""), "wall_seconds": round(wall, 1), "app_id": state["app_id"],
        "stopped_by": "watchdog", "containers_after": remaining})


def main() -> None:
    state_path = sys.argv[1]
    while os.path.exists(state_path):
        try:
            with open(state_path, encoding="utf-8") as handle:
                state = json.load(handle)
        except (OSError, json.JSONDecodeError):
            time.sleep(POLL_SECONDS)
            continue
        if not controller_alive(state["pid"]) or time.time() > state["deadline"]:
            settle(state, stop_app(state["app_id"]))
            try:
                os.remove(state_path)
            except FileNotFoundError:
                pass
            return
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
