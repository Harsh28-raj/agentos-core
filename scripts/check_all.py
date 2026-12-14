"""Runs CI's checks on this machine, so a batch can be pushed with `[skip ci]` (docs/TESTING.md "CI").

Mirrors .github/workflows/ci.yml job by job, grouped by the same areas as its `changes` filter:

    python scripts/check_all.py                    # every group
    python scripts/check_all.py --changed          # only groups whose files changed since origin/<branch> (like CI)
    python scripts/check_all.py --only backend,desktop
    python scripts/check_all.py --skip sidecar,docker,e2e
    python scripts/check_all.py --changed --list   # what would run, without running it

Each step's output goes to logs/check-all/<step>.log (gitignored); the end prints a pass / fail table and the tail of
every failed log. Exit code 1 when a step failed. `--python` picks the interpreter for the backend steps (a venv with
requirements-dev.txt), `--sidecar-python` the Python 3.11 one with packaging/requirements-build.txt.
"""
from __future__ import annotations

import argparse
import fnmatch
import shutil
import subprocess
import sys
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = ROOT / "logs" / "check-all"
TAIL_LINES = 30

# Same areas as the `changes` job in ci.yml. Editing ci.yml or this script checks everything.
EVERYTHING = (".github/workflows/ci.yml", "scripts/check_all.py")
AREAS: dict[str, tuple[str, ...]] = {
    "backend": ("backend/**", "docker-compose.yml"),
    "web": ("frontend/**", "packages/**", "package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml"),
    "desktop": ("apps/desktop/**", "packages/**", "package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml"),
    "shell": ("apps/desktop/src-tauri/**",),
}
IGNORED = ("docs/**", "*.md", "**/*.md")  # ci.yml paths-ignore


@dataclass(frozen=True, slots=True)
class Step:
    name: str
    areas: frozenset[str]  # runs when any of these areas is selected
    cwd: str  # relative to the repo root
    command: tuple[str, ...]
    needs: str | None = None  # a program that must be on PATH, else the step is skipped


@dataclass(frozen=True, slots=True)
class Outcome:
    step: Step
    status: str  # "pass" | "FAIL" | "skipped"
    seconds: float = 0.0
    note: str = ""


def steps(python: str, sidecar_python: str) -> list[Step]:
    """CI's jobs, in CI's order."""
    pnpm = ("pnpm", "--filter")
    return [
        Step("ruff", frozenset({"backend"}), "backend", (python, "-m", "ruff", "check", ".")),
        Step("pytest", frozenset({"backend"}), "backend", (python, "-m", "pytest", "-q", "-p", "no:cacheprovider")),
        Step("cli-version", frozenset({"backend"}), "backend", (python, "-m", "app.cli", "--version")),
        Step("frontend", frozenset({"web"}), ".", (*pnpm, "frontend", "check"), needs="pnpm"),
        Step("api-client", frozenset({"desktop"}), ".", (*pnpm, "api-client", "check"), needs="pnpm"),
        Step("chat-ui", frozenset({"desktop"}), ".", (*pnpm, "chat-ui", "check"), needs="pnpm"),
        Step("desktop", frozenset({"desktop"}), ".", (*pnpm, "desktop", "check"), needs="pnpm"),
        Step("e2e", frozenset({"desktop"}), ".", (*pnpm, "desktop", "test:e2e"), needs="pnpm"),
        Step("clippy", frozenset({"shell"}), "apps/desktop/src-tauri",
             ("cargo", "clippy", "--locked", "--all-targets", "--", "-D", "warnings"), needs="cargo"),
        Step("cargo-test", frozenset({"shell"}), "apps/desktop/src-tauri", ("cargo", "test", "--locked"),
             needs="cargo"),
        Step("sidecar", frozenset({"backend"}), "backend", (sidecar_python, "scripts/build_sidecar.py")),
        Step("docker", frozenset({"backend", "web"}), ".", ("docker", "compose", "build"), needs="docker"),
    ]


def _matches(path: str, patterns: Iterable[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, p) or (p.endswith("/**") and path.startswith(p[:-2])) for p in patterns)


def areas_for(paths: Iterable[str]) -> set[str]:
    """The areas CI would run for these changed files (forward slashes, relative to the repo root)."""
    paths = [p for p in paths if not _matches(p, IGNORED)]
    if any(p in EVERYTHING for p in paths):
        return set(AREAS)
    return {area for area, patterns in AREAS.items() if any(_matches(p, patterns) for p in paths)}


def changed_files(base: str) -> list[str]:
    """Committed, staged and unstaged changes since `base` (untracked files are not part of a push)."""
    out = subprocess.run(["git", "diff", "--name-only", base], cwd=ROOT, capture_output=True, text=True, check=True)
    return [line.strip() for line in out.stdout.splitlines() if line.strip()]


def select(all_steps: Sequence[Step], areas: set[str], skip: set[str]) -> list[Step]:
    return [s for s in all_steps if s.areas & areas and s.name not in skip]


def run(step: Step) -> Outcome:
    if step.needs and shutil.which(step.needs) is None:
        return Outcome(step, "skipped", note=f"{step.needs} not on PATH")
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log = LOG_DIR / f"{step.name}.log"
    command = list(step.command)
    if step.needs and sys.platform == "win32":
        command[0] = shutil.which(step.needs) or command[0]  # pnpm is a .cmd on Windows
    print(f"-> {step.name}: {' '.join(step.command)}", flush=True)
    started = time.perf_counter()
    with log.open("w", encoding="utf-8", errors="replace") as out:
        code = subprocess.run(command, check=False, cwd=ROOT / step.cwd, stdout=out,
                              stderr=subprocess.STDOUT).returncode
    seconds = time.perf_counter() - started
    return Outcome(step, "pass" if code == 0 else "FAIL", seconds, "" if code == 0 else f"exit {code}, see {log}")


def report(outcomes: Sequence[Outcome]) -> bool:
    print("\nstep          result   time")
    for o in outcomes:
        print(f"{o.step.name:<13} {o.status:<8} {o.seconds:6.0f}s  {o.note}")
    failed = [o for o in outcomes if o.status == "FAIL"]
    for o in failed:
        lines = (LOG_DIR / f"{o.step.name}.log").read_text(encoding="utf-8", errors="replace").splitlines()
        print(f"\n--- {o.step.name}: last {TAIL_LINES} lines ---", *lines[-TAIL_LINES:], sep="\n")
    print("\nAll checks passed." if not failed else f"\n{len(failed)} step(s) failed.")
    return not failed


def _names(value: str) -> set[str]:
    return {v.strip() for v in value.split(",") if v.strip()}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--changed", action="store_true", help="only areas changed since --base (like CI)")
    parser.add_argument("--base", default="@{upstream}", help="git revision for --changed (default: the upstream)")
    parser.add_argument("--only", type=_names, default=None, help=f"areas: {', '.join(AREAS)}")
    parser.add_argument("--skip", type=_names, default=set(), help="step names to leave out (e.g. sidecar,docker,e2e)")
    parser.add_argument("--list", action="store_true", help="print the steps that would run, then stop")
    parser.add_argument("--python", default=sys.executable, help="interpreter for the backend steps")
    parser.add_argument("--sidecar-python", default=sys.executable, help="Python 3.11 for the sidecar build")
    args = parser.parse_args(argv)

    areas = set(AREAS) if args.only is None else args.only
    if unknown := areas - set(AREAS):
        parser.error(f"unknown area(s): {', '.join(sorted(unknown))}")
    if args.changed:
        areas &= areas_for(changed_files(args.base))
    chosen = select(steps(args.python, args.sidecar_python), areas, args.skip)
    if not chosen:
        print("Nothing to check: no changed area (docs and Markdown are not checked, like CI).")
        return 0
    print(f"Areas: {', '.join(sorted(areas))} | steps: {', '.join(s.name for s in chosen)}\n", flush=True)
    if args.list:
        return 0
    return 0 if report([run(s) for s in chosen]) else 1


if __name__ == "__main__":
    sys.exit(main())
