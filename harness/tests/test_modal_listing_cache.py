import json
import subprocess

from hwchess import modal_watchdog


def test_parallel_container_checks_share_one_cli_call(tmp_path, monkeypatch):
    monkeypatch.setattr(modal_watchdog, "LISTING_CACHE", str(tmp_path / "containers.json"))
    calls = []

    def fake_run(argv, **_):
        calls.append(argv[3:5])
        return subprocess.CompletedProcess(argv, 0, stdout=json.dumps([{"app_id": "ap-1"}, {"app_id": "ap-2"}]))

    monkeypatch.setattr(modal_watchdog.subprocess, "run", fake_run)
    assert modal_watchdog.running_containers("ap-1") == 1
    assert modal_watchdog.running_containers("ap-2") == 1
    assert modal_watchdog.running_containers("ap-3") == 0
    assert calls == [["container", "list"]]


def test_a_stale_listing_is_refreshed(tmp_path, monkeypatch):
    import os
    monkeypatch.setattr(modal_watchdog, "LISTING_CACHE", str(tmp_path / "containers.json"))
    (tmp_path / "containers.json").write_text(json.dumps([{"app_id": "ap-1"}]))
    old = os.path.getmtime(tmp_path / "containers.json") - 60
    os.utime(tmp_path / "containers.json", (old, old))
    monkeypatch.setattr(modal_watchdog.subprocess, "run",
                        lambda argv, **_: subprocess.CompletedProcess(argv, 0, stdout="[]"))
    assert modal_watchdog.running_containers("ap-1") == 0


def test_stop_is_sent_once_while_containers_drain(tmp_path, monkeypatch):
    monkeypatch.setattr(modal_watchdog, "LISTING_CACHE", str(tmp_path / "containers.json"))
    stops, remaining = [], iter([3, 2, 0])
    monkeypatch.setattr(modal_watchdog.subprocess, "run",
                        lambda argv, **_: stops.append(argv) or subprocess.CompletedProcess(argv, 0, stdout=""))
    monkeypatch.setattr(modal_watchdog, "running_containers", lambda app: next(remaining))
    monkeypatch.setattr(modal_watchdog.time, "sleep", lambda s: None)
    assert modal_watchdog.stop_app("ap-9") == 0
    assert len(stops) == 1
