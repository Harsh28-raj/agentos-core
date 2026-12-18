"""Where the product name lives outside `backend/app`, and what a rename does with each place (D-31, P7.4).

`backend/app` is guarded by tests/test_brand.py; this covers the rest of the repo: the desktop shell, the TypeScript
packages, build and packaging files, extensions and CI. Every tracked file that contains the current name
(`brand.NAME`, any case) must match one entry of PLACES, so the rename checklist cannot go stale. Docs and Markdown
are left out: the rename rewrites prose by search and replace, keeping the decision log and the Done log as history.

    python scripts/brand_places.py           # the rename checklist, grouped; exit 1 on a file missing from PLACES
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# What a rename does with a place.
BRAND = "brand"      # a name constant or a manifest field: set the new name
BUILD = "build"      # the sidecar / image / binary name: rename together, in one commit, then rebuild
STORED = "stored"    # stored data, ids or a protocol: keep, or existing installs lose data (D-31)
REPO_URL = "repo"    # the GitHub repository URL: change only if the repository is renamed
PROSE = "prose"      # comments, help text, templates: rewrite the words
CATEGORIES = {
    BRAND: "Set the new name",
    BUILD: "Rename the sidecar / image / binary names together, then rebuild",
    STORED: "Keep as is: stored data or ids",
    REPO_URL: "Change only if the GitHub repository is renamed",
    PROSE: "Rewrite the words",
}


@dataclass(frozen=True, slots=True)
class Place:
    pattern: str  # fnmatch pattern on the repo-relative posix path
    category: str
    note: str


PLACES: tuple[Place, ...] = (
    # name constants and manifests
    Place("apps/desktop/src-tauri/src/brand.rs", BRAND, "ENV_PREFIX, CLI_NAME, SIDECAR_NAME, DISPLAY_NAME"),
    Place("packages/shared/src/brand.ts", BRAND, "BRAND.name (the `agentos_thread_` key in its comment is stored)"),
    Place("apps/desktop/src-tauri/tauri.conf.json", BRAND,
          "productName, window title, identifier (= brand.APP_IDENTIFIER: a new identifier is a new app data folder)"),
    Place("apps/desktop/src-tauri/Cargo.toml", BRAND, "description"),
    Place("backend/pyproject.toml", BRAND, "`name` and the `[project.scripts]` command (TOML cannot read brand.py)"),
    Place("NOTICE", BRAND, "product line"),
    Place("backend/.env.example", BRAND, "<ENV_PREFIX>_MODE, data folder examples"),
    # build, packaging and the sidecar
    Place("apps/desktop/src-tauri/src/sidecar/command.rs", BUILD, "sidecar path and the temp-folder prefix"),
    Place("apps/desktop/src-tauri/tauri.sidecar.conf.json", BUILD, "bundled sidecar folder"),
    Place("apps/desktop/src-tauri/windows/hooks.nsh", BUILD, "installer: sidecar process name, data folder"),
    Place("backend/packaging/*", BUILD, "PyInstaller spec, entry script, build requirements"),
    Place("backend/scripts/build_sidecar.py", BUILD, "sidecar build"),
    Place(".github/workflows/ci.yml", BUILD, "sidecar build and artifact names"),
    Place(".github/workflows/release.yml", BUILD, "release title `<name> v<version>`"),
    Place(".gitignore", BUILD, "built sidecar folder"),
    Place("backend/Dockerfile", BUILD, "image user and labels"),
    Place("frontend/Dockerfile", BUILD, "image label"),
    Place("docker-compose.yml", BUILD, "service, volume and database names (a new DB name needs a data move)"),
    Place("extensions/*/server/*/__main__.py", BUILD, "docstring: `agentosd ext-run`"),
    # stored data and ids
    Place("extensions/*/manifest.json", STORED,
          "`publisher`: the signing identity of the built-in extensions; a new one needs new signatures (P3.2)"),
    Place("frontend/src/pages/DashboardPage.tsx", STORED, "browser key `agentos_thread_<user>`"),
    Place("frontend/src/lib/api.ts", STORED, "in-page event name `agentos:logout`"),
    Place("apps/desktop/src-tauri/src/tray.rs", STORED, "tray id `agentos-tray` (internal; the menu text uses DISPLAY_NAME)"),
    Place("apps/desktop/src/features/appearance/preferences.ts", STORED, "localStorage key `agentos.appearance`"),
    Place("apps/desktop/src/features/home/HomeWidgets.tsx", STORED, "localStorage key `agentos.home.widgets`"),
    Place("apps/desktop/src/test/api.tsx", STORED, "test fixture paths"),
    Place("apps/desktop/e2e/*", STORED, "localStorage key `agentos.appearance`; the expected welcome heading"),
    # the repository URL
    Place(".github/ISSUE_TEMPLATE/config.yml", REPO_URL, "links to the repository"),
    Place("apps/desktop/src-tauri/tauri.updater.conf.json", REPO_URL, "update feed URL (installed apps keep the old one)"),
    Place("frontend/src/env.ts", REPO_URL, "install link default"),
    Place("frontend/.env.example", REPO_URL, "install link, product name"),
    Place("site/app.js", REPO_URL, "`REPO`: the releases the download page lists"),
    # prose
    Place(".github/ISSUE_TEMPLATE/bug_report.yml", PROSE, "questions and placeholders"),
    Place("backend/scripts/migrate_token.py", PROSE, "help text"),
    Place("frontend/src/components/insights/UsageSection.tsx", PROSE, "comment"),
    Place("apps/desktop/src/app/scenes/themes.ts", PROSE, "comment"),
    Place("site/index.html", PROSE, "download page: title, headings, help text, icon alt"),
    Place("backend/scripts/brand_places.py", PROSE, "this inventory"),
)

# Covered elsewhere or never renamed by hand.
SKIPPED = ("backend/app/*", "docs/*", "*.md", "*/tests/*", "*.test.ts", "*.test.tsx", "pnpm-lock.yaml",
           "backend/evals/*", "*/migrations/*")


@dataclass(frozen=True, slots=True)
class Hit:
    path: str
    count: int
    place: Place | None


def tracked_files(repo: Path = REPO) -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=repo, capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def place_of(path: str) -> Place | None:
    return next((p for p in PLACES if fnmatchcase(path, p.pattern)), None)


def scan(repo: Path, paths: Iterable[str], name: str) -> list[Hit]:
    """Every file among `paths` (not skipped) whose text contains `name`, case-insensitive."""
    needle = name.lower()
    hits = []
    for path in paths:
        if any(fnmatchcase(path, s) for s in SKIPPED):
            continue
        try:
            text = (repo / path).read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):  # binaries, deleted-but-tracked files
            continue
        count = text.lower().count(needle)
        if count:
            hits.append(Hit(path, count, place_of(path)))
    return hits


def checklist(hits: list[Hit]) -> str:
    lines = []
    for category, title in CATEGORIES.items():
        group = [h for h in hits if h.place and h.place.category == category]
        if group:
            lines.append(f"\n{title}:")
            lines += [f"  {h.path} ({h.count}): {h.place.note}" for h in group if h.place]
    unknown = [h.path for h in hits if h.place is None]
    if unknown:
        lines.append("\nNot in PLACES (add each one, or read the name from a brand constant):")
        lines += [f"  {path}" for path in unknown]
    return "\n".join(lines).lstrip("\n")


def main(argv: list[str] | None = None) -> int:
    sys.path.insert(0, str(REPO / "backend"))
    from app.core import brand

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--name", default=brand.NAME, help="the name to look for (default: brand.NAME)")
    args = parser.parse_args(argv)
    hits = scan(REPO, tracked_files(), args.name)
    print(checklist(hits))
    return 1 if any(h.place is None for h in hits) else 0


if __name__ == "__main__":
    sys.exit(main())
