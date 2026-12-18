"""Builds the desktop sidecar `agentosd` and smoke-tests it (SPEC-P1.4).

Freezes the backend with PyInstaller (packaging/agentosd.spec, one-dir), copies the folder to
apps/desktop/src-tauri/binaries/agentosd/ (bundled by `tauri.sidecar.conf.json`), then starts it the way the shell does
(`serve --port N --handshake --exit-with-parent`, desktop mode) and reports the budgets: size on disk, start to
`/health`, idle RAM, exit after stdin closes. Run from backend/ with the build venv's Python (Python 3.11):

    python scripts/build_sidecar.py            # build + copy + smoke test
    python scripts/build_sidecar.py --no-build # smoke-test the last build again
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from app.core import brand

logger = logging.getLogger("build_sidecar")

SIDECAR_NAME = f"{brand.NAME}d"  # must equal SIDECAR_NAME in apps/desktop/src-tauri/src/brand.rs (tested)
BACKEND = Path(__file__).resolve().parents[1]
SPEC_FILE = BACKEND / "packaging" / "agentosd.spec"
BUILD_DIR = BACKEND / "build" / "sidecar"
# The shell looks for <its folder>/agentosd/agentosd.exe (src-tauri/src/sidecar/command.rs, `bundled_sidecar`).
BUNDLED_DIR = BACKEND.parent / "apps" / "desktop" / "src-tauri" / "binaries" / SIDECAR_NAME

STARTUP_TIMEOUT_S = 120.0  # the shell allows 60 s (SPEC-P1.3); a cold first start on a CI runner is slower
HEALTH_POLL_S = 0.1
IDLE_SETTLE_S = 10.0  # let the scheduler's first jobs run before measuring idle RAM
EXIT_TIMEOUT_S = 10.0  # --exit-with-parent hard-exits after 5 s
IDLE_RAM_BUDGET_MB = 200  # FINAL_PLAN §11
RAM_BUDGET_BLOCKS = os.name == "nt"  # macOS (~210 MB) and Linux only warn until their idle memory is trimmed
STDERR_TAIL_LINES = 120  # room for the stack dump of a hung sidecar


class SmokeTestError(RuntimeError):
    """The frozen sidecar did not behave like the shell expects."""


@dataclass(frozen=True, slots=True)
class SmokeResult:
    startup_s: float  # process start to the first 200 from /health
    idle_ram_mb: float  # whole process tree after IDLE_SETTLE_S: private memory (Windows), else USS
    exit_s: float  # stdin closed to process exit


def parse_handshake(line: str, port: int) -> str:
    """The token from the sidecar's first stdout line (SPEC-P1.3), checked like the shell checks it."""
    try:
        data = json.loads(line)
    except json.JSONDecodeError as e:
        raise SmokeTestError(f"first stdout line is not JSON: {line[:80]!r}") from e
    if not isinstance(data, dict) or data.get("event") != "handshake":
        raise SmokeTestError("first stdout line is not a handshake")
    if data.get("port") != port:
        raise SmokeTestError(f"handshake port {data.get('port')} != {port}")
    token = data.get("token")
    if not isinstance(token, str) or not token:
        raise SmokeTestError("handshake has no token")
    return token


def size_mb(path: Path) -> float:
    files = [path] if path.is_file() else [p for p in path.rglob("*") if p.is_file()]
    return sum(p.stat().st_size for p in files) / 1_048_576


def exe_suffix() -> str:
    return ".exe" if os.name == "nt" else ""


def sidecar_executable(folder: Path, suffix: str) -> Path:
    """The executable inside a one-dir build: `<folder>/agentosd.exe` (its libraries sit in `<folder>/_internal`)."""
    return folder / f"{SIDECAR_NAME}{suffix}"


def built_folder() -> Path:
    return BUILD_DIR / "dist" / SIDECAR_NAME


def freeze() -> Path:
    """Runs PyInstaller; returns the one-dir build folder."""
    subprocess.run([sys.executable, "-m", "PyInstaller", str(SPEC_FILE), "--noconfirm", "--clean",
                    "--distpath", str(BUILD_DIR / "dist"), "--workpath", str(BUILD_DIR / "work")],
                   cwd=BACKEND, check=True)
    return built_folder()


def install(folder: Path, destination: Path = BUNDLED_DIR) -> Path:
    """Replaces `destination` with the build folder (a stale file from an older build must not survive)."""
    if not sidecar_executable(folder, exe_suffix()).is_file():
        raise FileNotFoundError(f"no {SIDECAR_NAME} build in {folder}: run without --no-build first")
    shutil.rmtree(destination, ignore_errors=True)
    shutil.copytree(folder, destination)
    return destination


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def smoke_test(executable: Path) -> SmokeResult:
    """Starts the sidecar like the shell (SPEC-P1.3) against a throwaway data root and measures it."""
    port = free_port()
    with tempfile.TemporaryDirectory(prefix=f"{SIDECAR_NAME}-smoke-", ignore_cleanup_errors=True) as home:
        started = time.perf_counter()
        process = subprocess.Popen([str(executable), "serve", "--port", str(port), "--handshake",
                                    "--exit-with-parent"], env=smoke_env(home), stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        stderr_tail = _drain(process.stderr)
        try:
            parse_handshake(_first_line(process), port)
            _drain(process.stdout)  # the shell drains stdout after the handshake too
            startup_s = _wait_healthy(process, port) - started
            time.sleep(IDLE_SETTLE_S)
            idle_ram_mb = _tree_memory_mb(process.pid)
            exit_s = _close_stdin_and_wait(process)
        except SmokeTestError:
            _dump_stacks(process)
            logger.error("sidecar stderr (tail):\n%s", "".join(stderr_tail))
            raise
        finally:
            if process.poll() is None:  # failed or interrupted: never leave a sidecar running
                process.kill()
                process.wait()
    return SmokeResult(startup_s=startup_s, idle_ram_mb=idle_ram_mb, exit_s=exit_s)


def _dump_stacks(process: subprocess.Popen[str]) -> None:
    """A hung sidecar prints every thread's stack on SIGUSR1 (packaging/agentosd.py), so the log shows where."""
    if process.poll() is None and hasattr(signal, "SIGUSR1"):
        process.send_signal(signal.SIGUSR1)
        time.sleep(2)  # let the dump reach the stderr reader


def smoke_env(home: str) -> dict[str, str]:
    # The data root is ~/.<name>/ (app.platform): a temporary home keeps the user's real database untouched.
    # The keychain is the real one; the local token it creates is the same one the desktop app uses.
    env = {**os.environ, brand.env_names("MODE")[0]: "desktop", "HOME": home, "USERPROFILE": home,
           "PYTHONUNBUFFERED": "1"}
    if sys.platform == "darwin" and os.environ.get("GITHUB_ACTIONS") == "true":
        # macOS looks for keychains under $HOME: with a temporary one, saving the token waits forever on a
        # "create a keychain" dialog. A CI runner is thrown away after the job, so its real home is safe to use.
        env["HOME"] = os.environ["HOME"]
    return env


def _first_line(process: subprocess.Popen[str]) -> str:
    box: list[str] = []
    reader = threading.Thread(target=lambda: box.append(process.stdout.readline()), daemon=True)
    reader.start()
    reader.join(STARTUP_TIMEOUT_S)
    if not box or not box[0]:
        raise SmokeTestError(f"no handshake line (exit code {process.poll()})")
    return box[0]


def _drain(stream) -> list[str]:
    """Reads a pipe in the background so the child never blocks on a full pipe; keeps the last lines."""
    tail: list[str] = []

    def pump() -> None:
        for line in stream:
            tail.append(line)
            del tail[:-STDERR_TAIL_LINES]

    threading.Thread(target=pump, daemon=True).start()
    return tail


def _wait_healthy(process: subprocess.Popen[str], port: int) -> float:
    deadline = time.perf_counter() + STARTUP_TIMEOUT_S
    while time.perf_counter() < deadline:
        if process.poll() is not None:
            raise SmokeTestError(f"exited before /health answered (code {process.returncode})")
        if _health_ok(port):
            return time.perf_counter()
        time.sleep(HEALTH_POLL_S)
    raise SmokeTestError(f"/health did not answer within {STARTUP_TIMEOUT_S:.0f} s")


def _health_ok(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as response:
            return response.status == 200
    except OSError:  # URLError, refused, reset: not up yet
        return False


def _tree_memory_mb(pid: int) -> float:
    """Memory the process tree owns, the same measure on every OS: Windows private committed memory (its working set
    can be trimmed to a few MB when idle), elsewhere USS, the pages no other process shares (RSS on macOS also counts
    system libraries every app maps). RSS only if USS cannot be read."""
    import psutil  # backend runtime dependency (collectors), so it is in the build venv

    root = psutil.Process(pid)
    total = 0
    for process in [root, *root.children(recursive=True)]:
        try:
            total += _owned_bytes(process, psutil)
        except psutil.NoSuchProcess:
            continue
    return total / 1_048_576


def _owned_bytes(process, psutil) -> int:
    info = process.memory_info()
    if hasattr(info, "private"):  # Windows
        return info.private
    try:
        return process.memory_full_info().uss
    except (psutil.AccessDenied, AttributeError):
        return info.rss


def _close_stdin_and_wait(process: subprocess.Popen[str]) -> float:
    closed = time.perf_counter()
    process.stdin.close()  # what the shell going away looks like to --exit-with-parent
    try:
        code = process.wait(EXIT_TIMEOUT_S)
    except subprocess.TimeoutExpired as e:
        raise SmokeTestError(f"still running {EXIT_TIMEOUT_S:.0f} s after stdin closed") from e
    if code != 0:
        raise SmokeTestError(f"exit code {code} after stdin closed (expected a clean 0)")
    return time.perf_counter() - closed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build, install and smoke-test the agentosd sidecar.")
    parser.add_argument("--no-build", action="store_true", help="smoke-test the last build without rebuilding")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)

    folder = install(built_folder() if args.no_build else freeze())
    files = sum(1 for p in folder.rglob("*") if p.is_file())
    logger.info("sidecar: %s (%.1f MB on disk, %d files)", folder, size_mb(folder), files)
    try:
        result = smoke_test(sidecar_executable(folder, exe_suffix()))
    except SmokeTestError as e:
        logger.error("smoke test failed: %s", e)
        return 1
    logger.info("start to /health: %.2f s | idle RAM: %.0f MB (budget %d) | exit after stdin close: %.2f s",
                result.startup_s, result.idle_ram_mb, IDLE_RAM_BUDGET_MB, result.exit_s)
    if result.idle_ram_mb >= IDLE_RAM_BUDGET_MB:
        if RAM_BUDGET_BLOCKS:
            logger.error("idle RAM over the %d MB budget", IDLE_RAM_BUDGET_MB)
            return 1
        # `::warning::` shows as an annotation on the GitHub Actions run
        logger.warning("::warning::idle RAM %.0f MB is over the %d MB budget (warning only on this OS)",
                       result.idle_ram_mb, IDLE_RAM_BUDGET_MB)
    return 0


if __name__ == "__main__":
    sys.exit(main())
