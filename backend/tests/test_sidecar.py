"""SPEC-P1.3: the backend as the desktop shell's sidecar (/health, handshake line, exit with the parent)."""
from __future__ import annotations

import io
import json
import threading

import pytest

from app import cli
from app.core import config, sidecar


def test_health_needs_no_auth(client):
    response = client.get("/health")
    assert response.status_code == 200 and response.json() == {"status": "ok"}


def test_handshake_line_is_one_json_line():
    line = sidecar.handshake_line(4321, "tok")
    assert "\n" not in line
    assert json.loads(line) == {"event": "handshake", "port": 4321, "token": "tok"}


def test_handshake_refused_outside_desktop_mode(monkeypatch, capsys):
    monkeypatch.setattr(config, "DESKTOP", False)
    monkeypatch.setattr("uvicorn.run", lambda *a, **kw: pytest.fail("must not start the server"))
    assert cli.main(["serve", "--handshake"]) == 2
    assert "desktop mode" in capsys.readouterr().err


def test_handshake_prints_port_and_token_before_serving(monkeypatch, capsys):
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr("app.core.desktop.local_token", lambda: "secret-token")
    order = []
    monkeypatch.setattr("uvicorn.run", lambda *a, **kw: order.append("serve"))
    assert cli.main(["serve", "--port", "5555", "--handshake"]) == 0
    first_line = capsys.readouterr().out.splitlines()[0]
    assert json.loads(first_line) == {"event": "handshake", "port": 5555, "token": "secret-token"}
    assert order == ["serve"]


def test_exit_with_parent_rejects_reload(capsys):
    assert cli.main(["serve", "--exit-with-parent", "--reload"]) == 2
    assert "--reload" in capsys.readouterr().err


def test_exit_with_parent_runs_a_server_without_access_log_in_sidecar_mode(monkeypatch):
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr("app.core.desktop.local_token", lambda: "t")
    seen = {}

    class FakeServer:
        def __init__(self, cfg):
            seen["access_log"] = cfg.access_log
            self.should_exit = False

        def run(self):
            seen["ran"] = True

    monkeypatch.setattr("uvicorn.Server", FakeServer)
    monkeypatch.setattr("app.core.sidecar.watch_parent", lambda stream, stop: seen.setdefault("watched", True))
    assert cli.main(["serve", "--handshake", "--exit-with-parent"]) == 0
    assert seen == {"access_log": False, "watched": True, "ran": True}


def test_watch_parent_requests_shutdown_on_eof_then_hard_exits():
    stopped, exited = threading.Event(), threading.Event()
    codes = []
    thread = sidecar.watch_parent(
        io.BytesIO(b"ignored input"), stopped.set, grace_s=0.01,
        hard_exit=lambda code: (codes.append(code), exited.set()),
    )
    thread.join(2)
    assert stopped.wait(2) and exited.wait(2)
    assert codes == [0]


_CHILD = """
import sys, threading
from app.core import sidecar
stopped = threading.Event()
sidecar.watch_parent(sys.stdin.buffer, stopped.set, grace_s=60, hard_exit=lambda code: None)
import numpy  # a native library loaded after the watcher started: hung forever on Windows (2026-12-13)
print("loaded", flush=True)
print("stopped" if stopped.wait(10) else "still running", flush=True)
"""


def test_watcher_on_a_real_pipe_lets_native_libraries_load_and_still_sees_eof():
    import queue
    import subprocess
    import sys
    from pathlib import Path

    child = subprocess.Popen([sys.executable, "-c", _CHILD], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, cwd=Path(__file__).resolve().parents[1], text=True)
    lines: queue.Queue[str] = queue.Queue()
    threading.Thread(target=lambda: [lines.put(line.strip()) for line in child.stdout], daemon=True).start()
    try:
        assert lines.get(timeout=60) == "loaded"  # the shell's pipe stays open and silent, as in the app
        child.stdin.close()                       # the shell goes away
        assert lines.get(timeout=15) == "stopped"
    finally:
        child.kill()


def test_watch_parent_treats_a_broken_pipe_as_eof():
    class Broken(io.RawIOBase):
        def read(self, n=-1):
            raise OSError("pipe broken")

    stopped = threading.Event()
    sidecar.watch_parent(Broken(), stopped.set, grace_s=60, hard_exit=lambda code: None).join(2)
    assert stopped.is_set()
