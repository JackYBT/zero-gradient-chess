import io
import json
import os
import sys
import tarfile

import pytest

from hwchess import modal_backend


def _bundle(build: list) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        manifest = json.dumps({"name": "test", "command": ["./run.sh"], "build": build}).encode()
        info = tarfile.TarInfo("engine.json")
        info.size = len(manifest)
        tar.addfile(info, io.BytesIO(manifest))
    return buffer.getvalue()


def test_a_failed_build_is_reported_and_built_again_on_retry(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(modal_backend, "REMOTE_JOB_ROOT", str(tmp_path))
    failing = [sys.executable, "-c", "import sys; sys.stderr.write('engine.cpp:1: error: no'); sys.exit(1)"]
    with pytest.raises(RuntimeError, match="engine.cpp:1: error: no"):
        modal_backend._materialize({}, {"net": _bundle(failing)}, "job")
    assert not os.path.exists(tmp_path / "job" / ".ready")
    # The retry lands in the same container: it must build again, not skip to a missing engine.
    working = [sys.executable, "-c", "open('engine', 'w').close()"]
    modal_backend._materialize({}, {"net": _bundle(working)}, "job")
    assert os.path.exists(tmp_path / "job" / "net" / "engine")
    assert os.path.exists(tmp_path / "job" / ".ready")
