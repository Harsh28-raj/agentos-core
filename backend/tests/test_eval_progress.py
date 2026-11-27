"""Resumable, model-pinned eval runs (evals/progress.py)."""
import json

import pytest

from evals import progress

GROQ_TPD = ("Error code: 429 - {'error': {'message': 'Rate limit reached for model `qwen/qwen3.8-27b` in organization "
            "`org_x` service tier `on_demand` on tokens per day (TPD): Limit 200000, Used 199564, Requested 627. "
            "Please try again in 1m22.5s.', 'type': 'tokens', 'code': 'rate_limit_exceeded'}}")
GROQ_TPM = ("Error code: 429 - {'error': {'message': 'Rate limit reached for model `qwen/qwen3.8-27b` ... on tokens "
            "per minute (TPM): Limit 8000, Used 7900, Requested 500.'}}")
CASES = [{"id": "a", "category": "x"}, {"id": "b", "category": "x"}, {"id": "c", "category": "y"}]


def test_daily_limit_is_recognised_but_per_minute_is_not():
    assert progress.is_daily_limit(GROQ_TPD)
    assert progress.is_daily_limit("... on requests per day (RPD): Limit 1000 ...")
    assert not progress.is_daily_limit(GROQ_TPM)  # per-minute limits are retried, not a reason to stop
    assert not progress.is_daily_limit("Connection error.") and not progress.is_daily_limit("")


def test_new_run_then_resume_skips_finished_cases(tmp_path):
    path = tmp_path / "baseline.json"
    state = progress.load_state(path, "baseline", "qwen/qwen3.8-27b", pinned=True)
    assert progress.pending(CASES, state) == CASES
    state["cases"]["a"] = {"id": "a", "pass": True, "models": ["qwen/qwen3.8-27b"]}
    progress.save_state(path, state)

    resumed = progress.load_state(path, "baseline", "qwen/qwen3.8-27b", pinned=True)
    assert [c["id"] for c in progress.pending(CASES, resumed)] == ["b", "c"]
    assert [r["id"] for r in progress.ordered_rows(CASES, resumed)] == ["a"]
    assert json.loads(path.read_text(encoding="utf-8"))["model"] == "qwen/qwen3.8-27b"
    assert not path.with_suffix(".json.tmp").exists()


def test_a_run_cannot_continue_with_another_model_or_mode(tmp_path):
    path = tmp_path / "baseline.json"
    progress.save_state(path, progress.new_state("baseline", "qwen/qwen3.8-27b", True))
    with pytest.raises(ValueError, match="same settings"):
        progress.load_state(path, "baseline", "openai/gpt-oss-20b", pinned=True)
    with pytest.raises(ValueError):
        progress.load_state(path, "baseline", "qwen/qwen3.8-27b", pinned=False)


def test_rows_answered_by_another_model_are_detected():
    assert progress.other_models({"models": ["qwen/qwen3.8-27b"]}, "qwen/qwen3.8-27b") == []
    assert progress.other_models({"models": ["qwen/qwen3.8-27b", "openai/gpt-oss-20b"]},
                                 "qwen/qwen3.8-27b") == ["openai/gpt-oss-20b"]
    assert progress.other_models({}, "qwen/qwen3.8-27b") == []
