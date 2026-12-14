"""scripts/check_all.py: the local stand-in for CI picks the same areas as ci.yml's `changes` filter."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[2] / "scripts" / "check_all.py"
_spec = importlib.util.spec_from_file_location("check_all", _PATH)
check_all = importlib.util.module_from_spec(_spec)
sys.modules["check_all"] = check_all  # dataclasses look their module up while the file runs
_spec.loader.exec_module(check_all)


@pytest.mark.parametrize(("paths", "areas"), [
    (["docs/STATUS.md", "README.md", "backend/README.md"], set()),  # docs and Markdown: nothing, like paths-ignore
    (["backend/app/routers/chat.py"], {"backend"}),
    (["docker-compose.yml"], {"backend"}),
    (["frontend/src/App.tsx"], {"web"}),
    (["packages/chat-ui/src/model.ts"], {"web", "desktop"}),
    (["pnpm-lock.yaml"], {"web", "desktop"}),
    (["apps/desktop/src/App.tsx"], {"desktop"}),
    (["apps/desktop/src-tauri/src/main.rs"], {"desktop", "shell"}),
    ([".github/workflows/ci.yml"], {"backend", "web", "desktop", "shell"}),
    (["scripts/check_all.py"], {"backend", "web", "desktop", "shell"}),
    (["extensions/foo/manifest.json"], set()),
])
def test_areas_match_the_ci_filter(paths, areas):
    assert check_all.areas_for(paths) == areas


def test_ci_yml_lists_the_same_area_patterns():
    ci = (_PATH.parents[1] / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for patterns in check_all.AREAS.values():
        for pattern in patterns:
            assert f'"{pattern}"' in ci, pattern


def test_steps_follow_the_chosen_areas_and_skips():
    all_steps = check_all.steps("py", "py311")
    names = [s.name for s in check_all.select(all_steps, {"backend"}, {"sidecar"})]
    assert names == ["ruff", "pytest", "cli-version", "docker"]
    assert [s.name for s in check_all.select(all_steps, {"shell"}, set())] == ["clippy", "cargo-test"]
    assert check_all.select(all_steps, set(), set()) == []


def test_a_missing_tool_skips_the_step(monkeypatch):
    monkeypatch.setattr(check_all.shutil, "which", lambda _name: None)
    step = check_all.Step("x", frozenset({"web"}), ".", ("nope",), needs="nope")
    assert check_all.run(step).status == "skipped"
