"""A stopped controller must leave no pool worker or detached raw CLI running."""
from __future__ import annotations

import json
import multiprocessing
import multiprocessing.util
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import pytest

from hwchess.match import MatchConfig, _worker_start
from hwchess.process_lifetime import controller_process_group


def _close_detached(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def _blocked_raw_call(root: str) -> None:
    # This detached sleeper stands in for agy, not a chess or API workload.
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], start_new_session=True)
    multiprocessing.util.Finalize(None, _close_detached, args=(child.pid,), exitpriority=20)
    Path(root, str(os.getpid()) + '.json').write_text(json.dumps({'worker': os.getpid(), 'raw_cli': child.pid}))
    while True:
        time.sleep(.1)


def _controller(root: str) -> None:
    config = MatchConfig(weights_path='', arm='B', opponent='random', openings='', pairs=1,
                         out_dir=root, player='random', workers=2)
    with controller_process_group():
        with multiprocessing.get_context('spawn').Pool(
                2, initializer=_worker_start, initargs=(config, True, os.getpid())) as pool:
            pool.map_async(_blocked_raw_call, [root, root])
            while not Path(root, 'exit').exists():
                time.sleep(.1)


def _alive(pid: int) -> bool:
    result = subprocess.run(['ps', '-p', str(pid), '-o', 'stat='], capture_output=True, text=True)
    return result.returncode == 0 and bool(result.stdout.strip()) and not result.stdout.strip().startswith('Z')


@pytest.mark.parametrize('termination', ['normal', 'term', 'kill'])
def test_controller_exit_cleans_workers_and_detached_raw_calls(tmp_path: Path, termination: str) -> None:
    repository = Path(__file__).resolve().parents[1]
    environment = os.environ.copy()
    environment['PYTHONPATH'] = str(repository)
    process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), str(tmp_path)],
                               cwd=repository, env=environment, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
    tracked = []
    try:
        deadline = time.monotonic() + 10
        while len(list(tmp_path.glob('*.json'))) < 2 and time.monotonic() < deadline:
            assert process.poll() is None, 'The controller exited before its workers started'
            time.sleep(.05)
        files = list(tmp_path.glob('*.json'))
        assert len(files) == 2, 'Both raw worker fixtures must be running before stopping the controller'
        for path in files:
            record = json.loads(path.read_text())
            tracked.extend([record['worker'], record['raw_cli']])
        assert all(_alive(pid) for pid in tracked)
        if termination == 'normal':
            (tmp_path / 'exit').touch()
        else:
            process.send_signal(signal.SIGTERM if termination == 'term' else signal.SIGKILL)
        process.wait(timeout=10)
        deadline = time.monotonic() + 8
        while any(_alive(pid) for pid in tracked) and time.monotonic() < deadline:
            time.sleep(.05)
        assert not any(_alive(pid) for pid in tracked), 'A worker or detached raw CLI survived its controller'
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        _close_detached(process.pid)
        for pid in tracked:
            _close_detached(pid)
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


if __name__ == '__main__':
    _controller(sys.argv[1])
