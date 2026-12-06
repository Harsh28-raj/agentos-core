"""Standalone packages stay standalone (D-33): each may import only itself (relative imports), the standard library
and its declared third-party dependencies. The app depends on them, never the reverse."""
import ast
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app"

PACKAGES = {
    # package folder: allowed third-party top-level modules (keep this list short: "minimal dependencies")
    "usage": {"sqlalchemy"},
    "providers": {"langchain_core", "langchain_groq", "langchain_openai", "langchain_anthropic"},
    "collectors": {"sqlalchemy", "anyio", "psutil"},  # the app injects the tuned engine for collectors.db (SPEC-P1.8)
    "search": {"watchdog", "pypdf", "numpy", "httpx"},  # watcher, lazy PDF parser, lazy cosine + Ollama client (P4.3)
    "health": set(),  # rules only: the app passes samples and OS facts in (SPEC-P2.5)
    "fast": set(),  # math + app matching; the app passes the Start Menu shortcut paths in (SPEC-P6.3)
}


def _imports(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name, 0
        elif isinstance(node, ast.ImportFrom):
            yield node.lineno, node.module or "", node.level


@pytest.mark.parametrize("package", sorted(PACKAGES))
def test_package_imports_only_itself_stdlib_and_its_dependencies(package):
    allowed = PACKAGES[package]
    offenders = []
    for path in sorted((APP / package).rglob("*.py")):
        for line, module, level in _imports(path):
            if level > 0:  # relative import: inside the package
                continue
            top = module.split(".")[0]
            if top == "__future__" or top in sys.stdlib_module_names or top in allowed:
                continue
            offenders.append(f"app/{package}/{path.relative_to(APP / package).as_posix()}:{line}: import {module}")
    assert not offenders, (f"app/{package} must stay self-contained (D-33): use relative imports for its own modules "
                           "and pass app settings in as arguments.\n" + "\n".join(offenders))


def test_app_code_may_depend_on_the_packages():
    """The allowed direction still works: the app imports the packages."""
    from app.core import pricing, usage_sources  # noqa: F401
    from app.db.models import AIUsage, all_metadata

    assert "ai_usage" in all_metadata().tables and AIUsage.__tablename__ == "ai_usage"
