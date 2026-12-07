"""Code sandbox (SPEC-P3.4): AppContainer + Job Object on Windows; desktop never runs code without it."""
from __future__ import annotations

import os
import socket
import sys
import textwrap
from pathlib import Path

import pytest

from app.ai.tools import code_interpreter
from app.ai.tools.sandbox_runtime import sandbox_command, stdlib_runtime
from app.core import config
from app.platform import Platform
from app.platform.sandbox import SandboxRun

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="the code sandbox exists on Windows only (v1)")


@pytest.fixture(scope="module")
def runtime_root(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("sandbox-runtime")


def run_code(tmp_path: Path, runtime_root: Path, code: str, **limits):
    from app.platform import win_sandbox

    work = tmp_path / "work"
    work.mkdir()
    script, out, err = work / "main.py", work / ".stdout", work / ".stderr"
    script.write_text(textwrap.dedent(code), encoding="utf-8")
    out.touch()
    err.touch()
    argv, readable = sandbox_command(script, runtime_root)
    result = win_sandbox.run(SandboxRun(argv, work, out, err, limits.pop("timeout_s", 20.0), readable, **limits))
    return result, out.read_text(encoding="utf-8", errors="replace"), err.read_text(encoding="utf-8", errors="replace")


# --- the Windows sandbox --------------------------------------------------------------------------------------

@windows_only
def test_code_runs_prints_and_can_write_its_own_folder(tmp_path, runtime_root):
    result, out, err = run_code(tmp_path, runtime_root, """
        open("result.txt", "w").write("42")
        print("answer", open("result.txt").read())
    """)
    assert (result.returncode, result.timed_out) == (0, False), err
    assert out.strip() == "answer 42"


@windows_only
def test_code_cannot_read_or_write_the_users_files(tmp_path, runtime_root):
    secret = tmp_path / "secret.txt"
    secret.write_text("top secret", encoding="utf-8")
    result, out, err = run_code(tmp_path, runtime_root, f"""
        for action in ("read", "write"):
            try:
                open(r"{secret}", "r" if action == "read" else "a").close()
                print(action, "LEAK")
            except PermissionError:
                print(action, "denied")
    """)
    assert out.split() == ["read", "denied", "write", "denied"], err
    assert secret.read_text(encoding="utf-8") == "top secret"


@windows_only
def test_code_has_no_network_not_even_loopback(tmp_path, runtime_root):
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        result, out, err = run_code(tmp_path, runtime_root, f"""
            import socket
            for host, port in (("127.0.0.1", {port}), ("1.1.1.1", 443)):
                try:
                    socket.create_connection((host, port), timeout=3).close()
                    print(host, "LEAK")
                except OSError as e:
                    print(host, "denied", type(e).__name__)
        """)
        server.setblocking(False)
        with pytest.raises(BlockingIOError):  # nothing ever reached the listening socket
            server.accept()
    lines = out.splitlines()
    assert lines[0].startswith("127.0.0.1 denied"), err
    assert lines[1].startswith("1.1.1.1 denied"), err


@windows_only
def test_code_sees_no_secrets_and_no_inherited_handles(tmp_path, runtime_root, monkeypatch):
    monkeypatch.setenv("SUPER_SECRET", "s3cret")
    leaked = tmp_path / "core-only.txt"
    leaked.write_text("core data", encoding="utf-8")
    fd = os.open(leaked, os.O_RDONLY)
    os.set_inheritable(fd, True)
    import msvcrt

    handle = msvcrt.get_osfhandle(fd)
    try:
        result, out, err = run_code(tmp_path, runtime_root, f"""
            import ctypes, os
            print(os.environ.get("SUPER_SECRET"), os.environ.get("GROQ_API_KEY"), flush=True)
            name = ctypes.create_unicode_buffer(1024)  # what the core's handle number points to here, if anything
            try:
                ctypes.windll.kernel32.GetFinalPathNameByHandleW({handle}, name, 1024, 0)
            except OSError:  # STATUS_INVALID_HANDLE: the number means nothing in this process
                pass
            print("LEAK" if "core-only" in name.value else "no handle")
        """)
    finally:
        os.close(fd)
    assert out.splitlines() == ["None None", "no handle"], err


@windows_only
def test_timeout_kills_the_code_and_everything_it_started(tmp_path, runtime_root):
    import psutil

    result, _, err = run_code(tmp_path, runtime_root, """
        import subprocess, sys
        child = subprocess.Popen([sys.executable, "-I", "-S", "-c", "import time; time.sleep(60)"])
        open("child.pid", "w").write(str(child.pid))
        while True:
            pass
    """, timeout_s=3.0)
    assert result.timed_out, err
    pid = int((tmp_path / "work" / "child.pid").read_text())
    assert not psutil.pid_exists(pid) or psutil.Process(pid).status() == psutil.STATUS_ZOMBIE


@windows_only
def test_memory_and_disk_limits_stop_the_code(tmp_path, runtime_root):
    result, _, err = run_code(tmp_path, runtime_root, "data = bytearray(400 * 1024 * 1024)\n",
                              memory_limit_bytes=128 * 1024 * 1024)
    assert result.returncode != 0 and "MemoryError" in err
    (tmp_path / "work").rename(tmp_path / "first")
    result, _, _ = run_code(tmp_path, runtime_root, """
        import sys
        while True:
            sys.stdout.write("x" * 65536)
    """, disk_limit_bytes=2 * 1024 * 1024)
    assert result.disk_limit_hit and not result.timed_out


@windows_only
def test_the_environment_is_built_from_scratch(tmp_path):
    from app.platform.win_sandbox import environment

    spec = SandboxRun(("x",), tmp_path, tmp_path / "o", tmp_path / "e", 1.0, env={"EXTRA": "1"})
    env = environment(spec, {"SYSTEMROOT": r"C:\Windows", "USERPROFILE": r"C:\Users\me", "GROQ_API_KEY": "k",
                             "PATH": r"C:\Python"})
    assert env["TEMP"] == str(tmp_path) and env["EXTRA"] == "1" and env["USERPROFILE"] == r"C:\Users\me"
    assert "GROQ_API_KEY" not in env and "PATH" not in env


# --- the stdlib runtime for checkouts -------------------------------------------------------------------------

def test_the_checkout_runtime_is_a_stdlib_only_copy_made_once(tmp_path):
    base = tmp_path / "python"
    (base / "Lib" / "site-packages" / "requests").mkdir(parents=True)
    (base / "Lib" / "json").mkdir()
    (base / "Lib" / "os.py").write_text("# os", encoding="utf-8")
    (base / "Lib" / "json" / "__init__.py").write_text("", encoding="utf-8")
    (base / "DLLs").mkdir()
    (base / "python.exe").write_bytes(b"MZ")
    (base / "python311.dll").write_bytes(b"MZ")
    (base / "LICENSE.txt").write_text("x", encoding="utf-8")
    home = stdlib_runtime(base, tmp_path / "rt")
    assert (home / "Lib" / "os.py").is_file() and (home / "Lib" / "json" / "__init__.py").is_file()
    assert not (home / "Lib" / "site-packages").exists() and not (home / "LICENSE.txt").exists()
    assert (home / "python.exe").is_file() and (home / "python311.dll").is_file()
    (base / "Lib" / "new.py").write_text("", encoding="utf-8")
    assert stdlib_runtime(base, tmp_path / "rt") == home and not (home / "Lib" / "new.py").exists()


# --- the interpreter on desktop ---------------------------------------------------------------------------------

def test_desktop_never_runs_code_without_a_sandbox(monkeypatch):
    monkeypatch.setattr(config, "ENABLE_CODE_INTERPRETER", True)
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr("app.platform.current", lambda: Platform())  # an OS with no sandbox
    ran = []
    monkeypatch.setattr(code_interpreter.subprocess, "Popen", lambda *a, **k: ran.append(a))
    assert code_interpreter.run_python("print(1)") == code_interpreter.NO_SANDBOX
    assert ran == []


@windows_only
def test_desktop_runs_approved_code_in_the_sandbox(monkeypatch, tmp_path, runtime_root):
    from app.platform.windows import WindowsPlatform

    class Desktop(WindowsPlatform):
        def data_dir(self) -> Path:
            return runtime_root.parent

    monkeypatch.setattr(config, "ENABLE_CODE_INTERPRETER", True)
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr("app.platform.current", lambda: Desktop())
    monkeypatch.setattr(code_interpreter, "RUNTIME_DIRNAME", runtime_root.name)
    out = code_interpreter.run_python("print(6 * 7)")
    # Same format as the server path. On the CI runner Python 3.13 may add a harmless start-up warning on stderr
    # ("Failed to find real location of ...python.exe", GOTCHAS), so only the output part is compared.
    assert out.startswith("Output:\n42\n") and "Traceback" not in out
