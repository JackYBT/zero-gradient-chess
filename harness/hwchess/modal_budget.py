"""Shared spend ledger and hard cap for every Modal job of this project.

All callers on a machine append to one ledger file, so the cap holds across processes.
Costs are upper bounds: a batch is billed for its whole wall time, start-up and builds
included, on every container it could have used, with a safety factor on the list price.
"""

from __future__ import annotations

import fcntl
import json
import os
import time
import uuid

LEDGER_ENV = "HWCHESS_MODAL_LEDGER"
CAP_ENV = "HWCHESS_MODAL_CAP_USD"
DEFAULT_LEDGER = os.path.join("~", ".hwchess", "modal-ledger.jsonl")
DEFAULT_CAP_USD = 420.0  # cumulative evaluation budget approved for the project
# Published Modal list prices per physical core second and per GiB second.
USD_PER_CORE_SECOND = 0.0000131
USD_PER_GIB_SECOND = 0.00000222
PRICE_SAFETY_FACTOR = 1.5  # covers price changes and billing granularity


class ModalCapExceeded(RuntimeError):
    """Starting this job could take recorded spend above the cap."""


def ledger_path() -> str:
    return os.path.expanduser(os.environ.get(LEDGER_ENV, DEFAULT_LEDGER))


def cap_usd() -> float:
    """The environment override, else the latest "cap" entry in the ledger, else DEFAULT_CAP_USD. A cap entry
    records each raise with its amount and approval, and takes effect at once without restarting anything.
    A cap entry whose usd is null means no cap: the result is infinity and every reservation fits."""
    if CAP_ENV in os.environ:
        return float(os.environ[CAP_ENV])
    cap = DEFAULT_CAP_USD
    try:
        with open(ledger_path(), encoding="utf-8") as handle:
            for line in handle:
                if '"cap"' in line:
                    entry = json.loads(line)
                    if entry.get("kind") == "cap":  # usd null removes the cap
                        cap = float("inf") if entry["usd"] is None else float(entry["usd"])
    except (OSError, ValueError):
        pass
    return cap


def raise_cap(usd: float | None, label: str) -> None:
    """Record a new cap in the ledger (for example "+100 USD, no chess budget limit, the coordinator 21:43 PT").
    usd None removes the cap."""
    os.makedirs(os.path.dirname(ledger_path()), exist_ok=True)
    with open(ledger_path(), "a", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(json.dumps({"kind": "cap", "id": f"cap-{uuid.uuid4().hex[:12]}", "usd": None if usd is None else round(usd, 2),
                                 "time": time.time(), "label": label}) + "\n")


def upper_bound_usd(containers: int, cores: float, memory_gib: float, seconds: float) -> float:
    """Cost of `containers` containers alive for `seconds`, at the list price times the safety factor."""
    rate = cores * USD_PER_CORE_SECOND + memory_gib * USD_PER_GIB_SECOND
    return containers * seconds * rate * PRICE_SAFETY_FACTOR


def _entries(handle) -> list[dict]:
    handle.seek(0)
    return [json.loads(line) for line in handle if line.strip()]


def _committed(entries: list[dict]) -> float:
    """Settled spend plus every reservation that has not been settled yet."""
    settled = {entry["id"]: entry["usd"] for entry in entries if entry["kind"] == "settled"}
    reserved = {entry["id"]: entry["usd"] for entry in entries if entry["kind"] == "reserved"}
    return sum(settled.values()) + sum(usd for ident, usd in reserved.items() if ident not in settled)


def spent_usd() -> float:
    """Upper bound of spend recorded so far, including jobs that are still open."""
    path = ledger_path()
    if not os.path.exists(path):
        return 0.0
    with open(path, encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_SH)
        return _committed(_entries(handle))


def reserve(usd: float, label: str) -> str:
    """Record a planned job before it starts. Raises ModalCapExceeded if it does not fit under the cap."""
    path = ledger_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        committed = _committed(_entries(handle))
        if committed + usd > cap_usd():
            raise ModalCapExceeded(
                f"{label}: {committed:.2f} USD already committed plus {usd:.2f} USD exceeds the cap of {cap_usd():.2f} USD")
        ident = uuid.uuid4().hex
        handle.seek(0, os.SEEK_END)
        handle.write(json.dumps({"kind": "reserved", "id": ident, "usd": round(usd, 6), "label": label,
                                 "pid": os.getpid(), "time": time.time()}) + "\n")
    return ident


def settle(ident: str, usd: float, details: dict | None = None) -> None:
    """Replace a reservation by the job's measured upper-bound cost."""
    with open(ledger_path(), "a", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(json.dumps({"kind": "settled", "id": ident, "usd": round(usd, 6), "time": time.time(),
                                 **(details or {})}) + "\n")


if __name__ == "__main__":
    print(f"{spent_usd():.2f} USD committed (upper bound) of a {cap_usd():.2f} USD cap")
