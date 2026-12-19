"""scripts/third_party_licenses.py: the notices file the desktop installers ship (parsing and rendering, no I/O)."""
from __future__ import annotations

import importlib.util
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[2] / "scripts" / "third_party_licenses.py"
_spec = importlib.util.spec_from_file_location("third_party_licenses", _PATH)
tpl = importlib.util.module_from_spec(_spec)
sys.modules["third_party_licenses"] = tpl  # dataclasses look their module up while the file runs
_spec.loader.exec_module(tpl)

DESKTOP = Path(__file__).resolve().parents[2] / "apps" / "desktop" / "src-tauri"


@dataclass
class FakeDist:
    name: str
    requires: list[str] = field(default_factory=list)

    @property
    def metadata(self):
        return {"Name": self.name}


def test_extras_only_requirements_are_not_runtime_ones():
    requires = ["httpx>=0.27", "pytest; extra == 'test'", 'colorama ; sys_platform == "win32"', "zope.interface"]
    assert tpl.runtime_requirements(requires) == ["httpx", "colorama", "zope.interface"]


def test_closure_follows_installed_requirements_and_drops_the_root():
    dists = {d.name: d for d in (FakeDist("app", ["Lib-A", "missing-on-this-os"]), FakeDist("lib-a", ["lib_b", "app"]),
                                 FakeDist("lib_b"))}
    lookup = lambda name: dists.get(tpl.normalize(name)) or dists.get(name)  # noqa: E731
    assert [d.name for d in tpl.dependency_closure("app", lookup)] == ["lib-a", "lib_b"]


@pytest.mark.parametrize(("path", "expected"), [
    ("httpx-0.28.dist-info/licenses/LICENSE.md", True),
    ("httpx-0.28.dist-info/LICENSE", True),
    ("LICENSE.txt", True),
    ("COPYING", True),
    ("somepkg/license.py", False),        # a module named like a licence
    ("somepkg/LICENSE", False),           # inside the package, not wheel metadata
    ("pkg-1.0.dist-info/license.pyc", False),
])
def test_python_license_files(path, expected):
    assert tpl.is_python_license_file(path) is expected


def _package(tmp_path: Path, *parts: str, files: dict[str, str]) -> Path:
    folder = tmp_path.joinpath(*parts)
    folder.mkdir(parents=True)
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
    return folder


def test_npm_report_reads_license_files_and_skips_workspace_packages(tmp_path):
    react = _package(tmp_path, "node_modules", "react", files={"LICENSE": "MIT © Meta", "index.js": "x"})
    ours = _package(tmp_path, "packages", "shared", files={"LICENSE": "ours"})
    report = {"MIT": [{"name": "react", "versions": ["19.0.0"], "paths": [str(react)]},
                      {"name": "shared", "versions": ["0.0.0"], "paths": [str(ours)]}]}
    assert tpl.npm_notices_from(report) == [tpl.Notice("npm", "react", "19.0.0", "MIT", ("MIT © Meta",))]


def test_cargo_metadata_skips_workspace_crates(tmp_path):
    serde = _package(tmp_path, "serde", files={"LICENSE-MIT": "mit text", "LICENSE-APACHE": "apache text",
                                               "Cargo.toml": ""})
    meta = {"workspace_members": ["desktop 0.1.0"],
            "packages": [{"id": "desktop 0.1.0", "name": "desktop", "version": "0.1.0", "license": None,
                          "manifest_path": str(tmp_path / "Cargo.toml")},
                         {"id": "serde 1.0", "name": "serde", "version": "1.0.0", "license": "MIT OR Apache-2.0",
                          "manifest_path": str(serde / "Cargo.toml")}]}
    [notice] = tpl.rust_notices_from(json.loads(json.dumps(meta)))
    assert (notice.name, notice.license, notice.texts) == ("serde", "MIT OR Apache-2.0", ("apache text", "mit text"))


def test_render_groups_dedupes_and_flags_missing_texts():
    notices = [tpl.Notice("Rust", "serde", "1.0.0", "MIT", ("mit text",)),
               tpl.Notice("Python", "httpx", "0.28", "BSD-3-Clause", ()),
               tpl.Notice("Python", "httpx", "0.28", "BSD-3-Clause", ())]
    text = tpl.render(notices)
    assert text.index("Python packages (1)") < text.index("Rust packages (1)")
    assert "npm packages" not in text
    assert text.count("httpx 0.28") == 1
    assert "(No licence file in the package; the licence above applies.)" in text
    assert "License: MIT\n" in text and "mit text" in text


def test_the_release_bundle_ships_the_file_the_script_writes():
    config = json.loads((DESKTOP / "tauri.sidecar.conf.json").read_text(encoding="utf-8"))
    source = tpl.DEFAULT_OUT.relative_to(DESKTOP).as_posix()
    assert config["bundle"]["resources"][source] == tpl.DEFAULT_OUT.name
