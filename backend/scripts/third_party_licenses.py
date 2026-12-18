"""License texts that ship with the frozen sidecar (SPEC-P1.4, D-56).

The BSD, MIT, Apache-2.0 and MPL-2.0 packages inside `orbaveld` require their copyright and license texts to go with
every binary copy, and PyInstaller does not collect them. `packaging/orbaveld.spec` calls `license_data` with the files
it is about to bundle; the result lands in `<bundle>/licenses/`: one folder per package plus an index.
"""
from __future__ import annotations

import os
import re
import sys
from collections.abc import Collection, Iterable
from importlib.metadata import Distribution
from pathlib import Path, PurePosixPath

LICENSES_DIR = "licenses"
INDEX_NAME = "THIRD_PARTY.txt"
# Parts of these end up in every frozen app (bootloader, run-time hooks), but not as files of their own
BUILD_TOOLS = frozenset({"pyinstaller", "pyinstaller-hooks-contrib"})
_LICENSE_FILE = re.compile(r"(licen[cs]e|copying|copyright|notice|third.?party)", re.IGNORECASE)
_SOURCE_LABELS = ("source", "source code", "repository", "github", "code", "homepage")  # PyPI link names, best first
_TEXT_SUFFIXES = frozenset({"", ".txt", ".md", ".rst", ".apache", ".bsd", ".mit"})


def _key(path: str | os.PathLike[str]) -> str:
    return os.path.normcase(os.path.abspath(path))


def bundled(distributions: Iterable[Distribution], sources: Iterable[str]) -> list[Distribution]:
    """The distributions that own at least one of the bundled source files, plus the build tools, by name."""
    wanted = {_key(source) for source in sources}
    found = [d for d in distributions
             if d.name.lower() in BUILD_TOOLS or any(_key(d.locate_file(f)) in wanted for f in d.files or ())]
    return sorted(found, key=lambda d: d.name.lower())


def license_files(dist: Distribution, excluded: Collection[str] = ()) -> list[PurePosixPath]:
    """License, notice and copyright texts of one distribution, without those of sub-packages that are not shipped."""
    return [f for f in dist.files or ()
            if _LICENSE_FILE.search(f.name) and f.suffix.lower() in _TEXT_SUFFIXES
            and not set(f.parts) & set(excluded)]


def _license_name(dist: Distribution) -> str:
    stated = dist.metadata.get("License-Expression") or dist.metadata.get("License") or ""
    classifiers = [c.rsplit("::", 1)[-1].strip() for c in dist.metadata.get_all("Classifier") or ()
                   if c.startswith("License ::")]
    first_line = stated.strip().split("\n", 1)[0]
    return first_line or ", ".join(classifiers) or "not stated"


def _source_url(dist: Distribution) -> str:
    links = (entry.split(",", 1) for entry in dist.metadata.get_all("Project-URL") or ())
    urls = {link[0].strip().lower(): link[-1].strip() for link in links}
    stated = next((urls[label] for label in _SOURCE_LABELS if label in urls), dist.metadata.get("Home-page"))
    return stated or f"https://pypi.org/project/{dist.name}/"


def index_text(dists: Iterable[Distribution], excluded: Collection[str] = ()) -> str:
    """One line per package; the source address is what MPL-2.0 section 3.2 asks for."""
    lines = ["Third-party software in this program. The license texts are in the folders next to this file.", ""]
    for dist in dists:
        note = "" if license_files(dist, excluded) else " | the package ships no license file"
        lines.append(f"{dist.name} {dist.version} | {_license_name(dist)} | {_source_url(dist)}{note}")
    return "\n".join(lines) + "\n"


def license_data(distributions: Iterable[Distribution], sources: Iterable[str], work_dir: Path,
                 excluded: Collection[str] = ()) -> list[tuple[str, str, str]]:
    """PyInstaller TOC entries (destination, source, "DATA") for every license text, Python's own and the index."""
    dists = bundled(distributions, sources)
    entries = [(f"{LICENSES_DIR}/{dist.name}-{dist.version}/{'/'.join(p for p in f.parts if p != '..')}",
                str(dist.locate_file(f)), "DATA")
               for dist in dists for f in license_files(dist, excluded)]
    python_license = Path(sys.base_prefix) / "LICENSE.txt"  # also covers OpenSSL, SQLite, libffi... in the Windows build
    if python_license.is_file():
        entries.append((f"{LICENSES_DIR}/Python/LICENSE.txt", str(python_license), "DATA"))
    work_dir.mkdir(parents=True, exist_ok=True)
    index = work_dir / INDEX_NAME
    index.write_text(index_text(dists, excluded), encoding="utf-8")
    return [*entries, (f"{LICENSES_DIR}/{INDEX_NAME}", str(index), "DATA")]
