"""License texts shipped with the frozen sidecar (scripts/third_party_licenses.py, D-56)."""
from __future__ import annotations

from importlib.metadata import Distribution, distributions
from pathlib import Path

import fastapi
import pytest

from scripts.third_party_licenses import BUILD_TOOLS, INDEX_NAME, LICENSES_DIR, bundled, license_data, license_files

PACKAGING = Path(__file__).resolve().parents[1] / "packaging"


def _install(site: Path, name: str, files: dict[str, str], metadata: str = "") -> Distribution:
    info = site / f"{name}-1.0.dist-info"
    files = {**files, f"{info.name}/METADATA": f"Metadata-Version: 2.4\nName: {name}\nVersion: 1.0\n{metadata}"}
    for path, text in files.items():
        (site / path).parent.mkdir(parents=True, exist_ok=True)
        (site / path).write_text(text, encoding="utf-8")
    (info / "RECORD").write_text("".join(f"{path},,\n" for path in files), encoding="utf-8")
    return Distribution.at(info)


@pytest.fixture
def site(tmp_path: Path) -> Path:
    return tmp_path / "site"


def test_only_bundled_packages_and_the_build_tools_are_listed(site: Path):
    used = _install(site, "used", {"used/__init__.py": ""})
    unused = _install(site, "unused", {"unused/__init__.py": ""})
    builder = _install(site, sorted(BUILD_TOOLS)[0], {"builder/__init__.py": ""})
    found = bundled([used, unused, builder], [str(site / "used" / "__init__.py")])
    assert [d.name for d in found] == [builder.name, "used"]


def test_license_texts_of_parts_that_are_not_shipped_are_left_out(site: Path):
    dist = _install(site, "pywin32", {"pywin32-1.0.dist-info/licenses/win32/License.txt": "BSD",
                                      "pywin32-1.0.dist-info/licenses/adodbapi/license.txt": "LGPL",
                                      "win32/license_check.py": "code, not a text"})
    assert [f.as_posix() for f in license_files(dist, ("adodbapi",))] == ["pywin32-1.0.dist-info/licenses/win32/License.txt"]


def test_entries_carry_the_texts_and_an_index(site: Path, tmp_path: Path):
    used = _install(site, "used", {"used/__init__.py": "", "used-1.0.dist-info/licenses/LICENSE": "MIT text"},
                    "License-Expression: MIT\nProject-URL: Changelog, https://example.com/log\n"
                    "Project-URL: Source, https://example.com/used\n")
    bare = _install(site, "bare", {"bare.py": ""})
    sources = [str(site / "used" / "__init__.py"), str(site / "bare.py")]
    entries = {destination: Path(source) for destination, source, kind in
               license_data([used, bare], sources, tmp_path / "work") if kind == "DATA"}
    assert entries[f"{LICENSES_DIR}/used-1.0/used-1.0.dist-info/licenses/LICENSE"].read_text("utf-8") == "MIT text"
    index = entries[f"{LICENSES_DIR}/{INDEX_NAME}"].read_text("utf-8")
    assert "used 1.0 | MIT | https://example.com/used\n" in index
    assert "bare 1.0 | not stated" in index and "ships no license file" in index


def test_real_installed_packages_are_found_by_their_files():
    [found] = [d for d in bundled(distributions(), [fastapi.__file__]) if d.name not in BUILD_TOOLS]
    assert found.name == "fastapi" and license_files(found)


def test_the_sidecar_spec_bundles_the_licenses():
    spec = (PACKAGING / "agentosd.spec").read_text(encoding="utf-8")
    assert "a.datas += license_data(" in spec
    assert '"LICENSE"), "licenses")' in spec and '"NOTICE"), "licenses")' in spec
