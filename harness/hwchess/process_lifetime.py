"""Keep local match workers and their subprocesses within the controller lifetime."""
from __future__ import annotations

from contextlib import contextmanager
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator

POLL_SECONDS = 0.2
SHUTDOWN_GRACE_SECONDS = 2.0


def _exit_on_signal(signum: int, _frame) -> None:
    # SystemExit unwinds active raw calls and runs multiprocessing finalizers.
    raise SystemExit(128 + signum)


def guard_worker_parent(parent_pid: int) -> None:
    """Exit through normal cleanup if the pool's original controller disappears."""
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, _exit_on_signal)
    if os.getppid() != parent_pid:
        raise SystemExit('The match controller exited before worker initialization')

    def watch() -> None:
        while os.getppid() == parent_pid:
            time.sleep(POLL_SECONDS)
        os.kill(os.getpid(), signal.SIGTERM)

    threading.Thread(target=watch, name='match-parent-watch', daemon=True).start()


def _signal_group(group: int, signum: int) -> bool:
    try:
        os.killpg(group, signum)
        return True
    except ProcessLookupError:
        return False


def watch_controller(parent_pid: int, group: int) -> None:
    """Independent reaper also covers SIGKILL, which bypasses Python finally blocks."""
    while os.getppid() == parent_pid:
        time.sleep(POLL_SECONDS)
    if not _signal_group(group, signal.SIGTERM):
        return
    deadline = time.monotonic() + SHUTDOWN_GRACE_SECONDS
    while time.monotonic() < deadline:
        if not _signal_group(group, 0):
            return
        time.sleep(POLL_SECONDS)
    _signal_group(group, signal.SIGKILL)


@contextmanager
def controller_process_group() -> Iterator[None]:
    """Use only at the head-to-head CLI entry point, never inside a shared host process."""
    if os.getpgrp() != os.getpid():
        os.setsid()
    group = os.getpgrp()
    if group != os.getpid():
        raise RuntimeError('The match controller does not own its process group')
    previous = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
    for signum in previous:
        signal.signal(signum, _exit_on_signal)
    subprocess.Popen([sys.executable, '-m', 'hwchess.process_lifetime', str(os.getpid()), str(group)],
                     start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    try:
        yield
    finally:
        # The controller must survive its own group signal long enough to exit.
        # The detached reaper kills any group member that ignores this signal.
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        _signal_group(group, signal.SIGTERM)
        for signum, handler in previous.items():
            signal.signal(signum, handler)


if __name__ == '__main__':
    watch_controller(int(sys.argv[1]), int(sys.argv[2]))
