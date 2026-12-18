"""The product name lives in app/core/brand.py (D-31): no new hard-coded names, and old env names keep working."""
import ast
import json
import re
from pathlib import Path

from app.core import brand, config

APP = Path(__file__).resolve().parents[1] / "app"
REPO = APP.parents[1]

# Literal names that must NOT follow a rename (stored data) or that sit in agent code frozen until the evals.
ALLOWED = {
    "core/brand.py": None,                               # the constants themselves
    "core/desktop.py": {"local@agentos.desktop"},        # stored identity of the desktop user
    "routers/chat.py": {"agentos_new:"},                 # stored checkpoint thread-key prefix
    "routers/system.py": {"agentos_new:"},
    "core/usage_sources.py": {"agentos"},                # stored ai_usage.source value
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
                text = node.value.lower().replace("agentos_vision", "")  # the vision doc's file name, not the product name
                if any(name in text for name in (brand.NAME, *brand.LEGACY_NAMES)) and not any(a in text for a in allowed):
                    offenders.append(f"{rel}:{node.lineno}: {node.value!r}")
    assert not offenders, "use app/core/brand.py instead of the literal name:\n" + "\n".join(offenders)


def test_names_after_the_rename():
    """Changing any of these moves or orphans data on every installed machine (SPEC-P7.4 "Existing data")."""
    assert (brand.NAME, brand.DISPLAY_NAME, brand.ENV_PREFIX) == ("orbavel", "Orbavel", "ORBAVEL")
    assert brand.HOME_DIRNAME == ".orbavel" and brand.KEYCHAIN_SERVICE == "orbavel"
    assert brand.LEGACY_HOME_DIRNAMES == (".agentos",) and brand.LEGACY_KEYCHAIN_SERVICES == ("agentos",)
    assert brand.env_names("MODE") == ["ORBAVEL_MODE", "AGENTOS_MODE"]


def test_the_shell_and_typescript_use_the_same_names():
    """The shell passes `<prefix>_MODE` to the backend it starts, so both must agree on the prefix."""
    rust = (REPO / "apps/desktop/src-tauri/src/brand.rs").read_text(encoding="utf-8")
    consts = dict(re.findall(r'pub const (\w+): &str = "([^"]+)"', rust))
    assert consts == {"DISPLAY_NAME": brand.DISPLAY_NAME, "ENV_PREFIX": brand.ENV_PREFIX, "CLI_NAME": brand.NAME,
                      "SIDECAR_NAME": f"{brand.NAME}d"}
    legacy = re.search(r"LEGACY_ENV_PREFIXES: &\[&str\] = &\[([^\]]*)\]", rust)
    assert legacy and tuple(re.findall(r'"(\w+)"', legacy.group(1))) == brand.LEGACY_ENV_PREFIXES
    shared = (REPO / "packages/shared/src/brand.ts").read_text(encoding="utf-8")
    assert f"name: '{brand.DISPLAY_NAME}'" in shared


def test_the_extension_publisher_is_not_the_product_name():
    """The signing identity stays when the product is renamed: built-ins name it and the shipped key belongs to it."""
    manifests = sorted((REPO / "extensions").glob("*/manifest.json"))
    assert manifests
    assert {json.loads(m.read_text(encoding="utf-8"))["publisher"] for m in manifests} == {brand.FIRST_PARTY_PUBLISHER}


def test_legacy_env_prefix_still_selects_the_mode(monkeypatch):
    monkeypatch.setattr(brand, "ENV_PREFIX", "NEWNAME")
    monkeypatch.setattr(brand, "LEGACY_ENV_PREFIXES", ("AGENTOS",))
    monkeypatch.delenv("NEWNAME_MODE", raising=False)
    monkeypatch.setenv("AGENTOS_MODE", "desktop")
    assert brand.env_names("MODE") == ["NEWNAME_MODE", "AGENTOS_MODE"]
    assert config._mode() == "desktop"
    monkeypatch.setenv("NEWNAME_MODE", "server")  # the new name wins
    assert config._mode() == "server"
