"""P2.1: extension manifest schema + loader (docs/specs/SPEC-P2.1-extension-manifest.md)."""
from __future__ import annotations

import ast
import copy
import json
import os
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.extensions import (
    ExtensionManifest,
    ExtensionRoot,
    ManifestCache,
    Permission,
    SemVer,
    default_roots,
    discover,
    user_extensions_dir,
)
from app.extensions.loader import MAX_MANIFEST_BYTES, current_core_version, parse_core_version
from app.platform import Platform

VALID = {
    "manifest_version": 1,
    "id": "ai-usage",
    "name": "AI Usage",
    "version": "1.0.0",
    "publisher": "agentos",
    "description": "Tracks AI spend.",
    "core": {"min": "0.1.0", "max": "1.9.0"},
    "permissions": ["files.read", "notifications"],
    "secrets": [{"name": "OPENROUTER_KEY", "description": "optional"}],
    "server": {"type": "python", "module": "ai_usage.server"},
    "ui": {"module": "ui/index.js", "slot": "panel"},
    "read_only_tools": ["usage_summary"],
}
CORE = SemVer(1, 0, 0)


def manifest(**changes) -> dict:
    data = copy.deepcopy(VALID)
    data.update(changes)
    return data


def rejects(data: dict, match: str) -> None:
    with pytest.raises(ValidationError, match=match):
        ExtensionManifest.model_validate(data)


def write_extension(root: Path, folder: str, data: dict | str, *, files: bool = True) -> Path:
    """An extension folder with its manifest and (by default) every file the valid manifest references."""
    path = root / folder
    path.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data)
    (path / "manifest.json").write_text(text, encoding="utf-8")
    if files:
        for rel in ("server/requirements.txt", "server/ai_usage/server.py", "ui/index.js", "server/run.exe"):
            (path / rel).parent.mkdir(parents=True, exist_ok=True)
            (path / rel).write_text("", encoding="utf-8")
    return path


# --- schema -----------------------------------------------------------------------------------------------------

def test_valid_manifest_parses_with_defaults():
    m = ExtensionManifest.model_validate(VALID)
    assert m.id == "ai-usage" and m.semver == SemVer(1, 0, 0)
    assert m.permissions == (Permission.FILES_READ, Permission.NOTIFICATIONS)
    assert m.server.root == "server" and m.server.requirements == "server/requirements.txt"
    assert m.full_trust is False
    minimal = ExtensionManifest.model_validate(
        {k: VALID[k] for k in ("manifest_version", "id", "name", "version", "publisher", "core", "server")}
    )
    assert minimal.permissions == () and minimal.secrets == () and minimal.ui is None


def test_manifest_is_frozen():
    m = ExtensionManifest.model_validate(VALID)
    with pytest.raises(ValidationError):
        m.id = "other"


@pytest.mark.parametrize("bad", ["AI-usage", "ab", "-abc", "abc-", "a_b", "a.b", "a b", "x" * 65, "con", "nul", "com1"])
def test_bad_id_rejected(bad):
    rejects(manifest(id=bad), "id")


def test_id_length_bounds_accepted():
    assert ExtensionManifest.model_validate(manifest(id="abc")).id == "abc"
    assert ExtensionManifest.model_validate(manifest(id="a" * 64)).id == "a" * 64


@pytest.mark.parametrize("bad", ["1.0", "01.0.0", "1.0.0-", "v1.0.0", "1.0.0-01", "1.0.0+", ""])
def test_bad_semver_rejected(bad):
    rejects(manifest(version=bad), "version")


def test_semver_precedence_follows_spec():
    ordered = ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta", "1.0.0-beta.2", "1.0.0-beta.11",
               "1.0.0-rc.1", "1.0.0", "1.0.1", "1.10.0", "2.0.0"]
    parsed = [SemVer.parse(v) for v in ordered]
    assert parsed == sorted(reversed(parsed))
    assert SemVer.parse("1.0.0+build.5") == SemVer.parse("1.0.0")
    assert str(SemVer.parse("1.2.3-rc.1+b7")) == "1.2.3-rc.1+b7"


def test_unknown_or_duplicate_permission_rejected():
    rejects(manifest(permissions=["files.read", "camera"]), "permissions")
    rejects(manifest(permissions=["network", "network"]), "listed twice")


def test_unknown_fields_rejected_everywhere():
    rejects(manifest(homepage="https://x"), "homepage")
    rejects(manifest(server={"type": "python", "module": "m", "env": {"A": "1"}}), "env")
    rejects(manifest(core={"min": "0.1.0", "below": "2.0.0"}), "below")
    rejects(manifest(server={"type": "docker", "image": "x"}), "server")


def test_manifest_version_must_be_1():
    rejects(manifest(manifest_version=2), "manifest_version")
    data = manifest()
    del data["manifest_version"]
    rejects(data, "manifest_version")


@pytest.mark.parametrize("bad", ["../x", "server/../../x", "/etc/passwd", "C:/x", "c:x", "a\\b", "a//b", "./a",
                                 "a/", "a/./b", "a\0b"])
def test_path_traversal_rejected(bad):
    rejects(manifest(server={"type": "executable", "path": bad}), "server")
    rejects(manifest(server={"type": "python", "module": "m", "requirements": bad}), "server")
    rejects(manifest(ui={"module": bad, "slot": "panel"}), "ui")


def test_python_module_and_ui_shape_checked():
    rejects(manifest(server={"type": "python", "module": "ai-usage.server"}), "module")
    rejects(manifest(server={"type": "python", "module": "os; rm"}), "module")
    rejects(manifest(ui={"module": "ui/index.html", "slot": "panel"}), "js")
    rejects(manifest(ui={"module": "ui/index.js", "slot": "sidebar"}), "slot")


@pytest.mark.parametrize("key", ["value", "default", "secret"])
def test_secret_value_rejected(key):
    rejects(manifest(secrets=[{"name": "OPENROUTER_KEY", key: "sk-live-123"}]), "secret names only")


def test_secret_names_checked():
    rejects(manifest(secrets=[{"name": "sk-live-123"}]), "secrets")
    rejects(manifest(secrets=["OPENROUTER_KEY"]), "secrets")
    rejects(manifest(secrets=[{"name": "A_KEY"}, {"name": "A_KEY"}]), "listed twice")


def test_read_only_tools_checked():
    rejects(manifest(read_only_tools=["bad name"]), "read_only_tools")
    rejects(manifest(read_only_tools=["a", "a"]), "listed twice")


def test_blank_labels_rejected():
    rejects(manifest(name="   "), "blank")
    rejects(manifest(publisher=""), "publisher")


# --- core version range -----------------------------------------------------------------------------------------

def test_core_range_validation():
    rejects(manifest(core={"min": "2.0.0", "max": "1.0.0"}), "lower than")
    rejects(manifest(core={"min": "1.0.0-beta"}), "plain")
    rejects(manifest(core={"min": "1.0.0+b1"}), "plain")
    rejects(manifest(core={"max": "1.0.0"}), "min")


@pytest.mark.parametrize(("core", "core_version", "ok"), [
    ({"min": "1.0.0"}, "1.0.0", True),
    ({"min": "1.0.0"}, "9.0.0", True),
    ({"min": "1.0.0"}, "0.9.9", False),
    ({"min": "0.1.0", "max": "1.2.0"}, "1.2.0", True),   # max is inclusive
    ({"min": "0.1.0", "max": "1.2.0"}, "1.2.1", False),
    ({"min": "1.0.0"}, "1.0.0-rc.1", True),              # only the release part of the core counts
])
def test_core_range_accepts(core, core_version, ok):
    m = ExtensionManifest.model_validate(manifest(core=core))
    assert m.core.accepts(SemVer.parse(core_version)) is ok


def test_core_version_from_package_metadata():
    assert parse_core_version("0.1.0.dev0") == SemVer(0, 1, 0)
    assert parse_core_version("1.2") == SemVer(1, 2, 0)
    assert parse_core_version("2.0.0rc1") == SemVer(2, 0, 0)
    assert parse_core_version("dev") is None
    assert current_core_version() is None or isinstance(current_core_version(), SemVer)


# --- full trust -------------------------------------------------------------------------------------------------

def test_full_trust_derived_from_shell_or_executable():
    assert ExtensionManifest.model_validate(manifest(permissions=["shell"])).full_trust
    assert ExtensionManifest.model_validate(manifest(server={"type": "executable", "path": "server/run.exe"})).full_trust
    assert not ExtensionManifest.model_validate(manifest(permissions=["network", "files.write"])).full_trust
    rejects(manifest(full_trust=False), "full_trust")  # never declared by the extension


# --- loader -----------------------------------------------------------------------------------------------------

def test_discover_loads_valid_extension(tmp_path):
    folder = write_extension(tmp_path, "ai-usage", VALID)
    result = discover([ExtensionRoot(tmp_path, builtin=True)], core_version=CORE, cache=ManifestCache())
    assert result.problems == ()
    assert [(e.id, e.folder, e.builtin) for e in result.extensions] == [("ai-usage", folder, True)]
    assert result.get("ai-usage").manifest.name == "AI Usage" and result.get("nope") is None


def test_python_package_entry_with_main(tmp_path):
    data = manifest(server={"type": "python", "module": "pkg"}, ui=None)
    folder = write_extension(tmp_path, "ai-usage", data, files=False)
    (folder / "server/pkg").mkdir(parents=True)
    (folder / "server/requirements.txt").write_text("", encoding="utf-8")
    (folder / "server/pkg/__main__.py").write_text("", encoding="utf-8")
    assert discover([ExtensionRoot(tmp_path)], core_version=CORE, cache=ManifestCache()).get("ai-usage")


def test_folder_name_must_equal_id(tmp_path):
    write_extension(tmp_path, "usage", VALID)
    result = discover([ExtensionRoot(tmp_path)], core_version=CORE, cache=ManifestCache())
    assert result.extensions == ()
    assert result.problems[0].id == "usage" and "does not match manifest id" in result.problems[0].reason


def test_duplicate_id_builtin_wins_even_when_broken(tmp_path):
    builtin, user = tmp_path / "builtin", tmp_path / "user"
    write_extension(builtin, "ai-usage", VALID)
    user_copy = write_extension(user, "ai-usage", manifest(version="9.0.0"))
    roots = [ExtensionRoot(builtin, builtin=True), ExtensionRoot(user)]
    result = discover(roots, core_version=CORE, cache=ManifestCache())
    assert result.get("ai-usage").builtin and result.get("ai-usage").manifest.version == "1.0.0"
    assert [(p.folder, "duplicate id" in p.reason) for p in result.problems] == [(user_copy, True)]

    (builtin / "ai-usage" / "manifest.json").write_text("{broken", encoding="utf-8")
    result = discover(roots, core_version=CORE, cache=ManifestCache())
    assert result.extensions == ()  # the user copy does not take over a broken built-in
    assert len(result.problems) == 2


def test_one_broken_extension_never_hides_the_others(tmp_path):
    write_extension(tmp_path, "good-one", manifest(id="good-one"))
    write_extension(tmp_path, "bad-json", "{not json")
    write_extension(tmp_path, "bad-schema", manifest(id="bad-schema", permissions=["root"]))
    (tmp_path / "empty-folder").mkdir()
    write_extension(tmp_path, "good-two", manifest(id="good-two"))
    (tmp_path / "stray-file.txt").write_text("x", encoding="utf-8")
    result = discover([ExtensionRoot(tmp_path)], core_version=CORE, cache=ManifestCache())
    assert [e.id for e in result.extensions] == ["good-one", "good-two"]
    reasons = {p.id: p.reason for p in result.problems}
    assert set(reasons) == {"bad-json", "bad-schema", "empty-folder"}
    assert "not valid JSON (line 1" in reasons["bad-json"]
    assert "permissions.0" in reasons["bad-schema"]
    assert reasons["empty-folder"] == "no manifest.json"


def test_missing_referenced_file_reported(tmp_path):
    folder = write_extension(tmp_path, "ai-usage", VALID)
    (folder / "ui/index.js").unlink()
    result = discover([ExtensionRoot(tmp_path)], core_version=CORE, cache=ManifestCache())
    assert result.problems[0].reason == "missing file: ui/index.js"
    (folder / "server/ai_usage/server.py").unlink()
    result = discover([ExtensionRoot(tmp_path)], core_version=CORE, cache=ManifestCache())
    assert "server/ai_usage/server.py or server/ai_usage/server/__main__.py" in result.problems[0].reason


def test_symlink_escaping_the_folder_rejected(tmp_path):
    outside = tmp_path / "outside.js"
    outside.write_text("", encoding="utf-8")
    folder = write_extension(tmp_path / "root", "ai-usage", VALID)
    (folder / "ui/index.js").unlink()
    try:
        os.symlink(outside, folder / "ui/index.js")
    except (OSError, NotImplementedError):
        pytest.skip("creating symlinks needs extra rights on this machine")
    result = discover([ExtensionRoot(tmp_path / "root")], core_version=CORE, cache=ManifestCache())
    assert "outside the extension folder" in result.problems[0].reason


def test_incompatible_core_reported_and_unknown_core_not_enforced(tmp_path):
    write_extension(tmp_path, "ai-usage", manifest(core={"min": "2.0.0"}))
    result = discover([ExtensionRoot(tmp_path)], core_version=CORE, cache=ManifestCache())
    assert result.problems[0].reason == "needs core >= 2.0.0; this core is 1.0.0"
    assert discover([ExtensionRoot(tmp_path)], core_version=None, cache=ManifestCache()).get("ai-usage")


def test_roots_missing_skipped_hidden_folders_ignored(tmp_path):
    write_extension(tmp_path, ".staging-ai-usage", "{broken")
    result = discover([ExtensionRoot(tmp_path / "missing"), ExtensionRoot(tmp_path)], core_version=CORE,
                      cache=ManifestCache())
    assert result.extensions == () and result.problems == ()


def test_root_that_is_a_file_reported(tmp_path):
    (tmp_path / "extensions").write_text("x", encoding="utf-8")
    result = discover([ExtensionRoot(tmp_path / "extensions")], core_version=CORE, cache=ManifestCache())
    assert len(result.problems) == 1 and "unreadable" in result.problems[0].reason


def test_bom_accepted_and_size_capped(tmp_path):
    write_extension(tmp_path, "ai-usage", "\ufeff" + json.dumps(VALID))
    write_extension(tmp_path, "huge-one", json.dumps(manifest(id="huge-one")) + " " * MAX_MANIFEST_BYTES)
    result = discover([ExtensionRoot(tmp_path)], core_version=CORE, cache=ManifestCache())
    assert [e.id for e in result.extensions] == ["ai-usage"]
    assert "larger than 64 KiB" in result.problems[0].reason


def test_problem_text_never_echoes_a_secret_value(tmp_path):
    secret = "sk-live-DO-NOT-LOG-9f8e7d"
    write_extension(tmp_path, "ai-usage", manifest(secrets=[{"name": "OPENROUTER_KEY", "value": secret}]))
    write_extension(tmp_path, "leaky-one", manifest(id="leaky-one", secrets=[{"name": secret}]))
    result = discover([ExtensionRoot(tmp_path)], core_version=CORE, cache=ManifestCache())
    assert len(result.problems) == 2
    assert all(secret not in p.reason for p in result.problems)
    assert "secret names only" in result.problems[0].reason


def test_manifest_cache_reuses_until_file_changes(tmp_path):
    folder = write_extension(tmp_path, "ai-usage", VALID)
    cache, roots = ManifestCache(), [ExtensionRoot(tmp_path)]
    first = discover(roots, core_version=CORE, cache=cache).get("ai-usage").manifest
    assert discover(roots, core_version=CORE, cache=cache).get("ai-usage").manifest is first

    path = folder / "manifest.json"
    path.write_text(json.dumps(manifest(version="1.1.0")), encoding="utf-8")
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
    second = discover(roots, core_version=CORE, cache=cache).get("ai-usage").manifest
    assert second is not first and second.version == "1.1.0"

    cache.clear()
    assert discover(roots, core_version=CORE, cache=cache).get("ai-usage").manifest is not second


def test_manifest_cache_keeps_failures_until_fixed(tmp_path, monkeypatch):
    folder = write_extension(tmp_path, "ai-usage", "{broken")
    cache, roots = ManifestCache(), [ExtensionRoot(tmp_path)]
    calls = []
    from app.extensions import loader
    real_parse = loader._parse
    monkeypatch.setattr(loader, "_parse", lambda *a: calls.append(a) or real_parse(*a))
    discover(roots, core_version=CORE, cache=cache)
    discover(roots, core_version=CORE, cache=cache)
    assert len(calls) == 1

    path = folder / "manifest.json"
    path.write_text(json.dumps(VALID), encoding="utf-8")
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
    assert discover(roots, core_version=CORE, cache=cache).get("ai-usage") and len(calls) == 2


def test_default_roots_use_the_platform_home(tmp_path):
    class FakePlatform(Platform):
        def home_dir(self) -> Path:
            return tmp_path / ".orbavel"

    platform = FakePlatform()
    assert user_extensions_dir(platform) == tmp_path / ".orbavel" / "extensions"
    roots = default_roots(tmp_path / "builtin", platform)
    assert roots == [ExtensionRoot(tmp_path / "builtin", builtin=True),
                     ExtensionRoot(tmp_path / ".orbavel" / "extensions", builtin=False)]


# --- boundaries -------------------------------------------------------------------------------------------------

EXTENSIONS = Path(__file__).resolve().parents[1] / "app" / "extensions"


def _absolute_imports(path: Path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from ((alias.name, ()) for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            yield node.module or "", tuple(alias.name for alias in node.names)


# The gateway (SPEC-P2.3) is the one bridge to the core's approval and redaction helpers: exactly these imports,
# each only in the file that needs it.
_BRIDGE_IMPORTS = {
    "gateway.py": {("langgraph.types", ("interrupt",)), ("app.core.hitl", ("resolve_approval",))},
    "output_filter.py": {("app.ai.redaction", ("REDACTED", "has_code_keyword", "redact_codes"))},
}
# Third-party libraries one file may use, beyond pydantic and the MCP SDK.
_FILE_LIBRARIES = {
    "signing.py": {"cryptography"},  # ed25519 release signatures (SPEC-P3.2)
    "registry.py": {"httpx"},        # registry index + release downloads, imported lazily (SPEC-P3.3)
    "host_client.py": {"httpx"},     # extension side of the core host API, runs in the extension (SPEC-P5.4b)
}


def _allowed(module: str, names: tuple[str, ...], *, app_modules: bool, bridge: set,
             libraries: set | frozenset = frozenset()) -> bool:
    top = module.split(".")[0]
    if top in libraries:
        return True
    if top in ("__future__", "pydantic") or top in sys.stdlib_module_names:
        return True
    if not app_modules:
        return False
    if top in ("mcp", "anyio"):  # the runtime (P2.2) speaks MCP through the official SDK
        return True
    if (module, names) in bridge:
        return True
    return (module == "app.platform" or module.startswith("app.platform.") or module == "app.core.brand"
            or (module == "app.core" and set(names) <= {"brand"}))


def test_extensions_import_only_platform_brand_stdlib_pydantic_and_the_mcp_sdk():
    offenders = []
    for path in sorted(EXTENSIONS.glob("*.py")):
        pure = path.name == "manifest.py"  # the schema imports nothing from the app at all
        bridge = _BRIDGE_IMPORTS.get(path.name, set())
        offenders += [f"{path.name}: {module}" for module, names in _absolute_imports(path)
                      if not _allowed(module, names, app_modules=not pure, bridge=bridge,
                                          libraries=_FILE_LIBRARIES.get(path.name, set()))]
    assert not offenders, "app/extensions must not depend on app.ai, app.db or routers:\n" + "\n".join(offenders)
