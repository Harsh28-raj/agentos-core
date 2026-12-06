"""The Python that sandboxed code runs on (SPEC-P3.4).

Frozen app: `agentosd code-run` from the installed bundle (small, owned by the app). Checkout (development, CI): a
minimal stdlib-only copy of the base interpreter in the app's data folder, made once per Python version. The sandbox
then needs read access only to that copy, never to the developer's whole Python install (granting it there walks
every installed package: 87k files and ~4 min on the owner's machine).
"""
from __future__ import annotations

import logging
import shutil
import sys
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

# Not copied: installed packages (sandboxed code gets the standard library only) and big parts code never needs.
_SKIP_LIB = frozenset({"site-packages", "test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3",
                       "__pycache__"})
_READY = ".complete"
_lock = threading.Lock()


def sandbox_command(script: Path, runtime_root: Path) -> tuple[tuple[str, ...], tuple[Path, ...]]:
    """(argv, folders the sandbox must be able to read) for running `script`."""
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        return (str(exe), "code-run", str(script)), (exe.parent,)
    home = stdlib_runtime(Path(getattr(sys, "_base_executable", None) or sys.executable).parent, runtime_root)
    # -I: no environment or user site; -S: no site-packages; -B: no bytecode files
    return (str(home / Path(sys.executable).name), "-I", "-S", "-B", str(script)), (home,)


def stdlib_runtime(base_home: Path, runtime_root: Path) -> Path:
    """`<runtime_root>/python<X.Y>`: the interpreter's executables and DLLs, `DLLs/` and the standard library.
    Built once (a marker file is written last, so a half copy is rebuilt)."""
    dest = runtime_root / f"python{sys.version_info.major}.{sys.version_info.minor}"
    with _lock:
        if (dest / _READY).is_file():
            return dest
        logger.info("Code sandbox: preparing a standard-library Python in %s (once)", dest)
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        for item in base_home.iterdir():
            if item.is_file() and item.suffix.lower() in (".exe", ".dll", ".zip", "._pth"):
                shutil.copy2(item, dest / item.name)
        if (base_home / "DLLs").is_dir():
            shutil.copytree(base_home / "DLLs", dest / "DLLs")
        shutil.copytree(base_home / "Lib", dest / "Lib", ignore=_ignore_extras)
        (dest / _READY).write_text(sys.version, encoding="utf-8")
        return dest


def _ignore_extras(folder: str, names: list[str]) -> set[str]:
    return {n for n in names if n in _SKIP_LIB}
