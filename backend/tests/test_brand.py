"""The product name lives in app/core/brand.py (D-31): no new hard-coded names, and old env names keep working."""
import ast
from pathlib import Path

from app.core import brand, config

APP = Path(__file__).resolve().parents[1] / "app"

# Literal names that must NOT follow a rename (stored data) or that sit in agent code frozen until the evals.
ALLOWED = {
    "core/brand.py": None,                               # the constants themselves
    "core/desktop.py": {"local@agentos.desktop"},        # stored identity of the desktop user
    "routers/chat.py": {"agentos_new:"},                 # stored checkpoint thread-key prefix
    "routers/system.py": {"agentos_new:"},
    "core/usage_sources.py": {"agentos"},                # stored ai_usage.source value
    "usage/store.py": {"agentos"},                       # (until the usage refactor moves it to core/usage_sources.py)
    "usage/report.py": {"AgentOS"},
    "ai/prompts.py": None,                               # frozen until the create_agent evals; renamed with the product
    "ai/tools/code_interpreter.py": {"agentos_code_"},
}


def _docstrings(tree: ast.AST) -> set[int]:
    ids = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                ids.add(id(first.value))
    return ids


def test_no_hard_coded_product_name_outside_brand():
    offenders = []
    for path in APP.rglob("*.py"):
        rel = path.relative_to(APP).as_posix()
        if "migrations" in rel:
            continue
        allowed = ALLOWED.get(rel, set())
        if allowed is None:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docs = _docstrings(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
                text = node.value.replace("AGENTOS_VISION", "")  # the vision doc's file name, not the product name
                if "agentos" in text.lower() and not any(a in text for a in allowed):
                    offenders.append(f"{rel}:{node.lineno}: {node.value!r}")
    assert not offenders, "use app/core/brand.py instead of the literal name:\n" + "\n".join(offenders)


def test_defaults_are_unchanged_until_the_rename():
    assert (brand.NAME, brand.DISPLAY_NAME, brand.ENV_PREFIX) == ("agentos", "AgentOS", "AGENTOS")
    assert brand.HOME_DIRNAME == ".agentos" and brand.KEYCHAIN_SERVICE == "agentos"


def test_legacy_env_prefix_still_selects_the_mode(monkeypatch):
    monkeypatch.setattr(brand, "ENV_PREFIX", "NEWNAME")
    monkeypatch.setattr(brand, "LEGACY_ENV_PREFIXES", ("AGENTOS",))
    monkeypatch.delenv("NEWNAME_MODE", raising=False)
    monkeypatch.setenv("AGENTOS_MODE", "desktop")
    assert brand.env_names("MODE") == ["NEWNAME_MODE", "AGENTOS_MODE"]
    assert config._mode() == "desktop"
    monkeypatch.setenv("NEWNAME_MODE", "server")  # the new name wins
    assert config._mode() == "server"
