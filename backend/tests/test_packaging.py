"""SPEC-P1.4: helpers of the sidecar build script (scripts/build_sidecar.py). The real freeze runs in CI, not here."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from scripts import build_sidecar as build

BACKEND = Path(__file__).resolve().parents[1]
DESKTOP = BACKEND.parent / "apps" / "desktop" / "src-tauri"


def test_sidecar_name_matches_the_shell():
    rust = (DESKTOP / "src" / "brand.rs").read_text(encoding="utf-8")
    assert re.search(r'SIDECAR_NAME: &str = "(\w+)"', rust).group(1) == build.SIDECAR_NAME == "agentosd"


def test_tauri_bundles_the_one_dir_build_where_the_shell_looks():
    config = json.loads((DESKTOP / "tauri.sidecar.conf.json").read_text(encoding="utf-8"))
    assert config["bundle"]["resources"] == {"binaries/agentosd": "agentosd"}
    assert build.BUNDLED_DIR == DESKTOP / "binaries" / "agentosd"
    command_rs = (DESKTOP / "src" / "sidecar" / "command.rs").read_text(encoding="utf-8")
    assert ".join(brand::SIDECAR_NAME)" in command_rs  # <shell folder>/agentosd/agentosd.exe


def test_main_tauri_config_does_not_require_the_sidecar():
    # tauri-build fails every `cargo build` / `tauri dev` when a bundled resource is missing (GOTCHAS)
    config = json.loads((DESKTOP / "tauri.conf.json").read_text(encoding="utf-8"))
    assert "resources" not in config["bundle"] and "externalBin" not in config["bundle"]


def test_sidecar_executable_is_inside_the_build_folder(tmp_path):
    assert build.sidecar_executable(tmp_path, ".exe") == tmp_path / "agentosd.exe"
    assert build.sidecar_executable(tmp_path, "") == tmp_path / "agentosd"


def _fake_build(root: Path) -> Path:
    folder = root / "dist" / "agentosd"
    (folder / "_internal").mkdir(parents=True)
    build.sidecar_executable(folder, build.exe_suffix()).write_bytes(b"exe")
    (folder / "_internal" / "lib.dll").write_bytes(b"lib")
    return folder


def test_install_replaces_the_previous_build(tmp_path):
    destination = tmp_path / "binaries" / "agentosd"
    (destination / "_internal").mkdir(parents=True)
    (destination / "_internal" / "stale.dll").write_bytes(b"old")
    build.install(_fake_build(tmp_path), destination)
    assert (destination / "_internal" / "lib.dll").is_file()
    assert not (destination / "_internal" / "stale.dll").exists()


def test_install_refuses_a_folder_without_the_executable(tmp_path):
    with pytest.raises(FileNotFoundError, match="--no-build"):
        build.install(tmp_path, tmp_path / "out")


def test_parse_handshake_returns_the_token():
    line = json.dumps({"event": "handshake", "port": 4321, "token": "tok"}) + "\n"
    assert build.parse_handshake(line, 4321) == "tok"


@pytest.mark.parametrize("line", [
    "INFO: Started server process\n",
    json.dumps({"event": "ready", "port": 4321, "token": "tok"}),
    json.dumps({"event": "handshake", "port": 9999, "token": "tok"}),
    json.dumps({"event": "handshake", "port": 4321, "token": ""}),
    json.dumps(["handshake"]),
])
def test_parse_handshake_rejects_what_the_shell_rejects(line):
    with pytest.raises(build.SmokeTestError):
        build.parse_handshake(line, 4321)


def test_size_mb_counts_a_file_or_a_whole_folder(tmp_path):
    (tmp_path / "a.bin").write_bytes(b"x" * 1_048_576)
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.bin").write_bytes(b"x" * 524_288)
    assert build.size_mb(tmp_path / "a.bin") == 1.0
    assert build.size_mb(tmp_path) == 1.5


def test_smoke_env_uses_desktop_mode_and_a_throwaway_home(tmp_path):
    env = build.smoke_env(str(tmp_path))
    assert env["AGENTOS_MODE"] == "desktop"
    assert env["HOME"] == env["USERPROFILE"] == str(tmp_path)


def test_build_files_are_where_the_script_expects_them():
    assert build.SPEC_FILE.is_file()
    assert (BACKEND / "packaging" / "agentosd.py").is_file()
    assert not (BACKEND / "packaging" / "__init__.py").exists()  # would shadow the PyPI `packaging` library


def test_build_requirements_pin_pyinstaller_exactly():
    lines = (BACKEND / "packaging" / "requirements-build.txt").read_text(encoding="utf-8").splitlines()
    pins = [line for line in lines if line.startswith("pyinstaller")]
    assert pins and all(re.fullmatch(r"[\w-]+==[\w.]+", pin) for pin in pins)
