"""Resumable eval runs pinned to one model (no side effects, so it can be unit-tested).

A named run (`--run baseline`, `--run after`) saves every finished case to evals/results/<run>.json. When the model's
daily limit is reached the run stops, the case in progress counts as *not run* (not failed), and running the same
command again on fresh quota continues with the remaining cases. A run file remembers its model, so a later day can
never mix in a different one: comparing two runs only makes sense if the same model answered every case in both.
"""
import json
import re
from pathlib import Path

# Groq: "Rate limit reached for model `x` ... on tokens per day (TPD): Limit 200000, Used ..."
_DAILY_LIMIT = re.compile(r"\((?:TPD|RPD)\)|tokens per day|requests per day", re.IGNORECASE)


class DailyLimitReached(Exception):
    """The pinned model's daily quota is used up: stop the run and resume on fresh quota."""


def is_daily_limit(error_text: str) -> bool:
    return bool(_DAILY_LIMIT.search(error_text or ""))


def new_state(run: str, model: str, pinned: bool) -> dict:
    return {"run": run, "model": model, "pinned": pinned, "cases": {}, "sessions": []}


def load_state(path: Path, run: str, model: str, pinned: bool) -> dict:
    """Loads a run file, or starts a new one. Raises ValueError if the file belongs to a different model/mode."""
    if not path.exists():
        return new_state(run, model, pinned)
    state = json.loads(path.read_text(encoding="utf-8"))
    if state.get("model") != model or state.get("pinned") != pinned:
        raise ValueError(
            f"Run '{run}' was started with model={state.get('model')!r}, pinned={state.get('pinned')}; "
            f"now model={model!r}, pinned={pinned}. Use the same settings, or a new --run name."
        )
    return state


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(path)  # never leave a half-written run file


def pending(cases: list[dict], state: dict) -> list[dict]:
    """Cases not finished yet, in golden-set order."""
    return [c for c in cases if c["id"] not in state["cases"]]


def ordered_rows(cases: list[dict], state: dict) -> list[dict]:
    """Finished rows in golden-set order."""
    return [state["cases"][c["id"]] for c in cases if c["id"] in state["cases"]]


def other_models(row: dict, model: str) -> list[str]:
    """Models other than the pinned one that answered this case (must be empty for a pinned run)."""
    return [m for m in row.get("models", []) if m != model]
