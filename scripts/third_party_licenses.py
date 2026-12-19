"""Third-party licence notices for the desktop installers (PRIVACY/legal pre-launch check, 2026-12-19).

MIT, BSD, Apache-2.0, LGPL, OFL and CC-BY all ask that their copyright and licence text travel with the program, so
the release build ships one text file listing every bundled dependency with its licence text. Three sources:

- Python: the backend distribution's runtime dependency closure, read from the environment that froze the sidecar,
  plus the Python runtime itself (PyInstaller bundles it; PSF licence).
- npm: the desktop app's production dependencies (`pnpm licenses list --prod`).
- Rust: every non-workspace crate in the shell's `cargo metadata`.

Any source that fails stops the script: an installer without its notices must not ship.

    python scripts/third_party_licenses.py                      # writes the file the release bundle picks up
    python scripts/third_party_licenses.py --out notices.txt
"""
from __future__ import annotations

import argparse
import importlib.metadata as metadata
import json
import re
import subprocess
import sys
import sysconfig
import tomllib
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BACKEND_PYPROJECT = REPO / "backend" / "pyproject.toml"
SHELL_MANIFEST = REPO / "apps" / "desktop" / "src-tauri" / "Cargo.toml"
DESKTOP_PACKAGE = "desktop"  # the pnpm workspace package of the desktop app
# Git-ignored, next to the frozen sidecar; tauri.sidecar.conf.json bundles it for release builds only.
DEFAULT_OUT = REPO / "apps" / "desktop" / "src-tauri" / "binaries" / "THIRD_PARTY_LICENSES.txt"

LICENSE_FILE = re.compile(r"^(licen[cs]e|copying|notice|copyright)([._-].*)?$", re.IGNORECASE)
CODE = frozenset({".py", ".pyc", ".pyi", ".pyd", ".so", ".dll", ".js", ".ts", ".rs"})
REQUIREMENT_NAME =re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
UNKNOWN = "UNKNOWN"
RULE = "=" * 78


@dataclass(frozen=True, slots=True)
class Notice:
    ecosystem: str  # "Python", "npm" or "Rust"
    name: str
    version: str
    license: str
    texts: tuple[str, ...]  # the package's licence / notice files, verbatim


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace").strip()


def license_texts(directory: Path) -> tuple[str, ...]:
    """The licence, copying and notice files at the top of a package folder, in name order."""
    if not directory.is_dir():
        return ()
    files = sorted(p for p in directory.iterdir() if p.is_file() and LICENSE_FILE.match(p.name))
    return tuple(read_text(p) for p in files)


# --- Python -------------------------------------------------------------------------------------------------------

def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def runtime_requirements(requires: Iterable[str]) -> list[str]:
    """Requirement names, without extras-only ones (`; extra == "x"`): those are not installed for the app."""
    names = []
    for requirement in requires:
        if re.search(r"extra\s*==", requirement):
            continue
        match = REQUIREMENT_NAME.match(requirement)
        if match:
            names.append(match.group(1))
    return names


def dependency_closure(root: str, lookup: Callable[[str], metadata.Distribution | None]) -> list[metadata.Distribution]:
    """Every installed distribution `root` needs at runtime, `root` excluded. A requirement not installed here is one
    whose platform marker does not apply, so it is not bundled either."""
    seen: dict[str, metadata.Distribution] = {}
    pending = [root]
    while pending:
        dist = lookup(pending.pop())
        if dist is None:
            continue
        key = normalize(dist.metadata["Name"])
        if key in seen:
            continue
        seen[key] = dist
        pending.extend(runtime_requirements(dist.requires or ()))
    seen.pop(normalize(root), None)
    return sorted(seen.values(), key=lambda d: normalize(d.metadata["Name"]))


def installed(name: str) -> metadata.Distribution | None:
    try:
        return metadata.distribution(name)
    except metadata.PackageNotFoundError:
        return None


def python_license(dist: metadata.Distribution) -> str:
    meta = dist.metadata
    expression = meta.get("License-Expression")
    if expression:
        return expression
    classifiers = [c.split("::")[-1].strip() for c in meta.get_all("Classifier") or () if c.startswith("License ::")]
    if classifiers:
        return " / ".join(classifiers)
    first_line = (meta.get("License") or "").strip().splitlines()
    return first_line[0][:80] if first_line else UNKNOWN


def is_python_license_file(relative: str) -> bool:
    """A licence file the wheel ships as metadata (`*.dist-info/...`) or at its top level; never a module such as
    `somepkg/license.py`."""
    path = Path(relative)
    in_metadata = any(part.endswith(".dist-info") for part in path.parts)
    return (in_metadata or len(path.parts) == 1) and bool(LICENSE_FILE.match(path.name)) and path.suffix not in CODE


def python_texts(dist: metadata.Distribution) -> tuple[str, ...]:
    files = sorted((f for f in dist.files or () if is_python_license_file(str(f))), key=str)
    return tuple(read_text(Path(dist.locate_file(f))) for f in files)


def python_runtime_notice() -> Notice:
    """The interpreter PyInstaller bundles. Its licence ships next to the standard library (or the prefix on Windows)."""
    candidates = (Path(sysconfig.get_paths()["stdlib"]) / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE.txt")
    found = next((p for p in candidates if p.is_file()), None)
    texts = (read_text(found),) if found else ()
    version = ".".join(map(str, sys.version_info[:3]))
    return Notice("Python", "Python (runtime)", version, "PSF-2.0", texts)


def python_notices(root: str) -> list[Notice]:
    if installed(root) is None:
        raise SystemExit(f"{root} is not installed in this Python: run `pip install -e backend` first")
    notices = [python_runtime_notice()]
    for dist in dependency_closure(root, installed):
        notices.append(Notice("Python", dist.metadata["Name"], dist.version, python_license(dist), python_texts(dist)))
    return notices


def backend_distribution_name(pyproject: Path = BACKEND_PYPROJECT) -> str:
    return tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["name"]


# --- npm ----------------------------------------------------------------------------------------------------------

def npm_notices_from(report: Mapping[str, list[dict]]) -> list[Notice]:
    """Parse `pnpm licenses list --json`: {licence: [{name, versions, paths, ...}]}. Workspace packages are ours."""
    notices = []
    for license_id, packages in report.items():
        for package in packages:
            paths = [Path(p) for p in package.get("paths", ())]
            if paths and "node_modules" not in paths[0].parts:
                continue
            texts = license_texts(paths[0]) if paths else ()
            for version in package.get("versions", ()) or ("",):
                notices.append(Notice("npm", package["name"], version, license_id or UNKNOWN, texts))
    return notices


def npm_notices() -> list[Notice]:
    pnpm = "pnpm.cmd" if sys.platform == "win32" else "pnpm"
    output = run([pnpm, "licenses", "list", "--prod", "--json", "--filter", DESKTOP_PACKAGE])
    return npm_notices_from(json.loads(output))


# --- Rust ---------------------------------------------------------------------------------------------------------

def rust_notices_from(cargo_metadata: Mapping) -> list[Notice]:
    """Parse `cargo metadata`: every package except the workspace's own crates."""
    own = set(cargo_metadata.get("workspace_members", ()))
    notices = []
    for package in cargo_metadata["packages"]:
        if package["id"] in own:
            continue
        directory = Path(package["manifest_path"]).parent
        license_id = package.get("license") or (f"see {package['license_file']}" if package.get("license_file")
                                                 else UNKNOWN)
        notices.append(Notice("Rust", package["name"], package["version"], license_id, license_texts(directory)))
    return notices


def rust_notices(manifest: Path = SHELL_MANIFEST) -> list[Notice]:
    output = run(["cargo", "metadata", "--format-version", "1", "--manifest-path", str(manifest)])
    return rust_notices_from(json.loads(output))


# --- Output -------------------------------------------------------------------------------------------------------

def run(command: list[str]) -> str:
    result = subprocess.run(command, cwd=REPO, capture_output=True, text=True, encoding="utf-8", check=False)
    if result.returncode != 0:
        raise SystemExit(f"{' '.join(command)} failed:\n{result.stderr.strip()}")
    return result.stdout


def render_notice(notice: Notice) -> Iterator[str]:
    yield RULE
    yield f"{notice.name} {notice.version}".rstrip()
    yield f"License: {notice.license}"
    yield RULE
    yield from (text + "\n" for text in notice.texts)
    if not notice.texts:
        yield "(No licence file in the package; the licence above applies.)\n"


def render(notices: Iterable[Notice]) -> str:
    """One plain-text document, grouped by ecosystem, each group in name order, duplicates removed."""
    unique = {(n.ecosystem, n.name.lower(), n.version): n for n in notices}
    lines = ["Third-party software notices",
             "",
             "This application includes the third-party software listed below. Each part keeps its own licence;",
             "its copyright notice and licence text are reproduced here as those licences require.",
             ""]
    for ecosystem in ("Python", "npm", "Rust"):
        group = sorted((n for n in unique.values() if n.ecosystem == ecosystem), key=lambda n: (n.name.lower(), n.version))
        if not group:
            continue
        lines += ["", f"{ecosystem} packages ({len(group)})", ""]
        for notice in group:
            lines.extend(render_notice(notice))
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"output file (default: {DEFAULT_OUT})")
    args = parser.parse_args(argv)
    notices = [*python_notices(backend_distribution_name()), *npm_notices(), *rust_notices()]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(notices), encoding="utf-8")
    counts = {e: sum(n.ecosystem == e for n in notices) for e in ("Python", "npm", "Rust")}
    print(f"Wrote {args.out}: " + ", ".join(f"{count} {e}" for e, count in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
