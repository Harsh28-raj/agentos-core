"""Python code interpreter tool.

SECURITY: this runs model-written code on the API server. It is disabled unless
ENABLE_CODE_INTERPRETER=true. When enabled:
  - every run pauses for human approval with the exact code (interrupt), because a prompt
    injected through an email or web page could otherwise get code executed;
  - the child gets no secrets in its environment, an isolated interpreter (-I) and a
    throw-away working directory;
  - on POSIX it gets CPU, memory, file-size and process-count limits, set by a bootstrap
    inside the child (no preexec_fn, which is unsafe in a threaded server), and the whole
    process group is killed on timeout. macOS rejects the memory limit (RLIMIT_AS), so there
    only the CPU, file-size and process limits apply;
  - stdout/stderr go to files capped by the file-size limit, never to unbounded pipes.
That reduces the blast radius but it is NOT a real sandbox (no network or filesystem
isolation) - see docs/SECURITY.md.

DESKTOP MODE (SPEC-P3.4): code runs only through `Platform.run_sandboxed` (Windows: AppContainer with no network and
no access to the user's files, Job Object limits, timeout). Where no sandbox exists it does not run at all.
"""
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from langchain_core.tools import tool
from langgraph.types import interrupt

from app.core import config
from app.core.hitl import resolve_approval

MAX_OUTPUT_CHARS = 4000
MAX_CODE_CHARS = 20_000
MEMORY_LIMIT_BYTES = 512 * 1024 * 1024
FILE_LIMIT_BYTES = 10 * 1024 * 1024
MAX_PROCESSES = 32

# Applies the limits inside the child, then runs the user's script as __main__.
_BOOTSTRAP = """
import resource, runpy, sys
cpu, mem, fsize, nproc = (int(v) for v in sys.argv[2:6])
for res, value in ((resource.RLIMIT_CPU, cpu), (resource.RLIMIT_AS, mem),
                   (resource.RLIMIT_FSIZE, fsize), (resource.RLIMIT_NPROC, nproc)):
    hard = resource.getrlimit(res)[1]
    if hard != resource.RLIM_INFINITY:
        value = min(value, hard)  # a limit can never be raised above the hard limit
    try:
        resource.setrlimit(res, (value, value))
    except (ValueError, OSError):
        # macOS refuses RLIMIT_AS below the address space Python has already reserved (several GB),
        # which used to crash every run there. The other limits still apply; real memory isolation
        # comes from the per-OS sandbox (docs/AGENTOS_VISION.md section 4.2).
        pass
script = sys.argv[1]
sys.argv = [script]
runpy.run_path(script, run_name="__main__")
"""


def _safe_env() -> dict:
    env = {"PYTHONIOENCODING": "utf-8", "LANG": "C.UTF-8"}
    if os.name == "nt":
        # Windows Python cannot even start without SYSTEMROOT
        for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP"):
            if os.environ.get(key):
                env[key] = os.environ[key]
        env["PATH"] = os.environ.get("SYSTEMROOT", r"C:\Windows")
    else:
        env.update({"PATH": "/usr/bin:/bin", "HOME": "/tmp"})
    return env


def _command(script: str) -> list[str]:
    if os.name == "posix":
        limits = [config.CODE_TIMEOUT_SECONDS, MEMORY_LIMIT_BYTES, FILE_LIMIT_BYTES, MAX_PROCESSES]
        return [sys.executable, "-I", "-c", _BOOTSTRAP, script, *map(str, limits)]
    return [sys.executable, "-I", script]


def _kill(proc: subprocess.Popen) -> None:
    try:
        if os.name == "posix":
            os.killpg(proc.pid, signal.SIGKILL)  # the child and anything it spawned
        else:
            proc.kill()
    except (ProcessLookupError, PermissionError, OSError):
        pass
    proc.wait()


def _read(path: str) -> str:
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read(MAX_OUTPUT_CHARS + 1)


def _exit_note(returncode: int | None) -> str:
    """Explains an abnormal exit. A process killed by a resource limit has no output of its own, and used to be
    reported as "executed successfully" (seen on macOS, where RLIMIT_CPU can fire before the wall-clock timeout)."""
    if not returncode:
        return ""
    if returncode < 0:  # POSIX: killed by a signal
        sig = -returncode
        if sig == getattr(signal, "SIGXCPU", None):
            return f"Error: Code execution timed out (CPU time limit of {config.CODE_TIMEOUT_SECONDS} seconds)."
        if sig == getattr(signal, "SIGXFSZ", None):
            return "Error: Code was stopped for writing too much output or file data (file size limit)."
        try:
            name = signal.Signals(sig).name
        except ValueError:
            name = str(sig)
        return f"Error: Code was killed by signal {name} (a resource limit was probably reached)."
    return f"Error: Code exited with status {returncode}."


RUNTIME_DIRNAME = "sandbox-runtime"  # under the data folder: the stdlib-only Python a checkout runs code on
NO_SANDBOX = ("Running code needs the code sandbox, which this computer's OS does not have yet. "
              "Explain the solution or compute it step by step instead.")


def _run_sandboxed(code: str) -> str:
    from app.ai.tools.sandbox_runtime import sandbox_command
    from app.platform import Unsupported, current
    from app.platform.sandbox import SandboxError, SandboxRun

    if not current().has_code_sandbox():  # before building the runtime copy, which is Windows-shaped
        return NO_SANDBOX
    with tempfile.TemporaryDirectory(prefix="agentos_code_") as workdir:
        work = Path(workdir)
        script, out_path, err_path = work / "main.py", work / ".stdout", work / ".stderr"
        script.write_text(code, encoding="utf-8")
        out_path.touch()
        err_path.touch()
        argv, readable = sandbox_command(script, current().data_dir() / RUNTIME_DIRNAME)
        run = SandboxRun(argv, work, out_path, err_path, float(config.CODE_TIMEOUT_SECONDS), readable,
                         memory_limit_bytes=MEMORY_LIMIT_BYTES, disk_limit_bytes=FILE_LIMIT_BYTES)
        try:
            result = current().run_sandboxed(run)
        except SandboxError as e:
            return f"Error: the code sandbox could not start ({e})."
        if isinstance(result, Unsupported):
            return NO_SANDBOX
        if result.timed_out:
            return f"Error: Code execution timed out after {config.CODE_TIMEOUT_SECONDS} seconds."
        if result.disk_limit_hit:
            return "Error: Code was stopped for writing too much output or file data (file size limit)."
        return _format(_read(str(out_path)), _read(str(err_path)), result.returncode)


def run_python(code: str) -> str:
    """Executes already-approved code. Callers must have obtained human approval."""
    if not config.ENABLE_CODE_INTERPRETER:
        return ("The code interpreter is disabled on this server (ENABLE_CODE_INTERPRETER is off). "
                "Explain the solution or compute it step by step instead.")
    if config.DESKTOP:  # never unsandboxed on a person's own computer (SPEC-P3.4)
        return _run_sandboxed(code)
    with tempfile.TemporaryDirectory(prefix="agentos_code_") as workdir:
        script = os.path.join(workdir, "main.py")
        out_path, err_path = os.path.join(workdir, ".stdout"), os.path.join(workdir, ".stderr")
        with open(script, "w", encoding="utf-8") as f:
            f.write(code)
        try:
            with open(out_path, "wb") as out, open(err_path, "wb") as err:
                proc = subprocess.Popen(
                    _command(script), cwd=workdir, env=_safe_env(), stdin=subprocess.DEVNULL,
                    stdout=out, stderr=err, start_new_session=(os.name == "posix"),
                )
                try:
                    proc.wait(timeout=config.CODE_TIMEOUT_SECONDS)
                except subprocess.TimeoutExpired:
                    _kill(proc)
                    return f"Error: Code execution timed out after {config.CODE_TIMEOUT_SECONDS} seconds."
            stdout, stderr = _read(out_path), _read(err_path)
        except Exception as e:
            return f"Error executing code: {e}"
    return _format(stdout, stderr, proc.returncode)


def _format(stdout: str, stderr: str, returncode: int | None) -> str:
    output = ""
    if stdout:
        output += f"Output:\n{stdout}\n"
    if stderr:
        output += f"Error:\n{stderr}\n"
    note = _exit_note(returncode)
    if note and not stderr:  # a traceback already explains a normal error exit
        output += note
    output = output or "Code executed successfully with no output."
    return output[:MAX_OUTPUT_CHARS]


@tool
def python_code_interpreter(code: str) -> str:
    """Executes the given Python code snippet and returns its output (stdout/stderr).
    Useful for math, data processing, and logical reasoning. Print the values you need.
    Requires human approval of the exact code before it runs."""
    if not config.ENABLE_CODE_INTERPRETER:
        return run_python(code)
    if len(code) > MAX_CODE_CHARS:
        return f"Error: code is longer than {MAX_CODE_CHARS} characters."
    approved, edits = resolve_approval(interrupt({
        "message": ("Awaiting approval to run Python code in the sandbox" if config.DESKTOP
                    else "Awaiting approval to run Python code on the server"),
        "tool": "python_code_interpreter",
        "action": "run_code",
        "code": code,
    }))
    if not approved:
        return "Running the code was cancelled by the user."
    return run_python(str(edits.get("code") or code))
