"""Packaging and the `agentos` command (pyproject.toml, app/cli.py)."""
import re
import tomllib
from pathlib import Path

import pytest

from app import cli

BACKEND = Path(__file__).resolve().parents[1]
PYPROJECT = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--version"])
    assert exit_info.value.code == 0
    assert re.match(r"agentos \S+", capsys.readouterr().out)


def test_serve_starts_uvicorn_locally_by_default(monkeypatch):
    calls = []
    monkeypatch.setattr("uvicorn.run", lambda *a, **kw: calls.append((a, kw)))
    assert cli.main(["serve"]) == 0
    (args, kwargs), = calls
    assert args == ("app.main:app",)
    assert kwargs["host"] == "127.0.0.1" and kwargs["workers"] == 1 and kwargs["reload"] is False


def test_serve_options(monkeypatch):
    calls = []
    monkeypatch.setattr("uvicorn.run", lambda *a, **kw: calls.append(kw))
    cli.main(["serve", "--host", "0.0.0.0", "--port", "8080", "--reload"])
    assert calls == [{"host": "0.0.0.0", "port": 8080, "reload": True, "workers": 1}]


def test_no_command_prints_help(capsys):
    assert cli.main([]) == 1
    assert "serve" in capsys.readouterr().out


def test_console_script_and_dependencies_come_from_requirements():
    project = PYPROJECT["project"]
    assert project["scripts"]["agentos"] == "app.cli:main"
    assert "dependencies" in project["dynamic"]
    assert PYPROJECT["tool"]["setuptools"]["dynamic"]["dependencies"]["file"] == ["requirements.txt"]


def test_dev_extra_matches_requirements_dev():
    lines = (BACKEND / "requirements-dev.txt").read_text(encoding="utf-8").splitlines()
    pins = sorted(line.strip() for line in lines if line.strip() and not line.startswith(("-r", "#")))
    assert sorted(PYPROJECT["project"]["optional-dependencies"]["dev"]) == pins


def test_ruff_config_lives_in_pyproject_only():
    assert not (BACKEND / "ruff.toml").exists()
    assert PYPROJECT["tool"]["ruff"]["lint"]["select"] == ["E", "F", "W", "I", "B", "UP"]
