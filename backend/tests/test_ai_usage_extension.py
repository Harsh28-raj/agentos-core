"""AI Usage as the first built-in extension (SPEC-P2.4, D-46): core-runtime built-ins, the extension's reports, the
shipped folder end to end over MCP stdio, the usage refresh job and `ext-run`."""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core import usage_sources
from app.db.models import AIUsage, all_metadata
from app.extensions import ExtensionManifest, LoadedExtension
from app.extensions.core_runtime import CONTEXT_ENV, EXT_RUN_COMMAND, CoreRuntime
from app.extensions.envs import EnvError, EnvManager
from app.extensions.host import _core_launch, default_builtin_dir
from app.extensions.loader import ExtensionRoot, ManifestCache, discover
from app.extensions.runner import CoreLaunch, build_launch
from app.extensions.supervisor import ExtensionState, Supervisor, SupervisorOptions
from app.usage import report, waste

REPO = Path(__file__).resolve().parents[2]
SHIPPED = REPO / "extensions"
SERVER_ROOT = SHIPPED / "ai-usage" / "server"
USER = "7"


def _server_module():
    if str(SERVER_ROOT) not in sys.path:
        sys.path.insert(0, str(SERVER_ROOT))
    return importlib.import_module("ai_usage_ext.server")


def manifest(server: dict, ext_id: str = "core-ext") -> ExtensionManifest:
    return ExtensionManifest.model_validate({
        "manifest_version": 1, "id": ext_id, "name": "Core ext", "version": "1.0.0", "publisher": "tests",
        "core": {"min": "0.1.0"}, "server": server,
    })


def write_ext(root: Path, ext_id: str, server: dict, *, requirements: bool = False) -> Path:
    folder = root / ext_id
    (folder / "server" / "mod").mkdir(parents=True)
    (folder / "server" / "mod" / "__main__.py").write_text("print('hi')\n", encoding="utf-8")
    if requirements:
        (folder / "server" / "requirements.txt").write_text("# none\n", encoding="utf-8")
    (folder / "manifest.json").write_text(json.dumps(manifest(server, ext_id).model_dump(mode="json")),
                                          encoding="utf-8")
    return folder


CORE_SERVER = {"type": "python", "runtime": "core", "module": "mod"}
# Absolute on every OS and free of ":" (a drive letter would split PYTHONPATH on POSIX, where pathsep is ":").
REPO_BACKEND = Path(__file__).resolve().parents[1]
CHECKOUT = CoreRuntime(Path("C:/py/python.exe"), frozen=False, import_root=REPO_BACKEND)
FROZEN = CoreRuntime(Path("C:/app/agentosd.exe"), frozen=True, import_root=None)


# --- manifest and discovery -------------------------------------------------------------------------------------

def test_runtime_defaults_to_isolated_and_accepts_core_only():
    assert manifest({"type": "python", "module": "mod"}).server.runtime == "isolated"
    assert manifest(CORE_SERVER).server.uses_core_runtime
    with pytest.raises(ValidationError):
        manifest({**CORE_SERVER, "runtime": "host"})


def test_core_runtime_builtin_needs_no_requirements_file(tmp_path):
    write_ext(tmp_path / "builtin", "core-ext", CORE_SERVER)
    result = discover([ExtensionRoot(tmp_path / "builtin", builtin=True)], core_version=None, cache=ManifestCache())
    assert [e.id for e in result.extensions] == ["core-ext"] and not result.problems


def test_user_extensions_cannot_use_the_core_runtime(tmp_path):
    write_ext(tmp_path / "user", "core-ext", CORE_SERVER, requirements=True)
    result = discover([ExtensionRoot(tmp_path / "user")], core_version=None, cache=ManifestCache())
    assert not result.extensions
    assert result.problems[0].reason == "runtime core is reserved for built-in extensions"


def test_the_shipped_ai_usage_extension_is_a_valid_core_runtime_builtin():
    result = discover([ExtensionRoot(default_builtin_dir(), builtin=True)], core_version=None, cache=ManifestCache())
    ext = next(e for e in result.extensions if e.id == "ai-usage")
    assert ext.builtin and ext.manifest.server.uses_core_runtime
    assert set(ext.manifest.read_only_tools) == {"usage_summary", "usage_waste"}
    assert not ext.manifest.full_trust and not ext.manifest.secrets


# --- launch ---------------------------------------------------------------------------------------------------

def loaded(tmp_path: Path, server: dict, *, builtin: bool = True) -> LoadedExtension:
    return LoadedExtension(manifest(server), tmp_path / "core-ext", builtin=builtin)


def test_checkout_launch_uses_the_core_interpreter_with_backend_on_the_path(tmp_path):
    spec = build_launch(loaded(tmp_path, CORE_SERVER), None, {}, CoreLaunch(CHECKOUT, '{"user_id": "1"}'))
    assert spec.command == str(CHECKOUT.executable) and spec.args == ("-m", "mod")
    assert spec.env["PYTHONPATH"].split(os.pathsep) == [str(tmp_path / "core-ext" / "server"), str(REPO_BACKEND)]
    assert spec.env[CONTEXT_ENV] == '{"user_id": "1"}'
    assert "PYTHONNOUSERSITE" not in spec.env  # the core's packages may live in the user site (pip --user)


def test_frozen_launch_goes_through_ext_run(tmp_path):
    spec = build_launch(loaded(tmp_path, CORE_SERVER), None, {}, CoreLaunch(FROZEN, "{}"))
    assert spec.command == str(FROZEN.executable) and spec.args == (EXT_RUN_COMMAND, "mod")
    assert spec.env["PYTHONPATH"] == str(tmp_path / "core-ext" / "server")


def test_isolated_extensions_never_get_the_context(tmp_path):
    spec = build_launch(loaded(tmp_path, {"type": "python", "module": "mod"}), Path("venv/python"), {},
                        CoreLaunch(CHECKOUT, '{"secret": "no"}'))
    assert CONTEXT_ENV not in spec.env and spec.command == str(Path("venv/python"))
    assert spec.env["PYTHONNOUSERSITE"] == "1"  # their own venv only, never the user's packages


@pytest.mark.parametrize("builtin, core", [(True, None), (False, CoreLaunch(CHECKOUT, "{}"))])
def test_core_runtime_without_the_core_or_outside_builtins_fails_to_start(tmp_path, builtin, core):
    with pytest.raises(EnvError):
        build_launch(loaded(tmp_path, CORE_SERVER, builtin=builtin), None, {}, core)


def test_no_environment_is_built_for_core_runtime(tmp_path):
    async def never(*_args, **_kwargs):
        raise AssertionError("uv must not run for a core-runtime built-in")

    assert asyncio.run(EnvManager(run=never).ensure(loaded(tmp_path, CORE_SERVER))) is None


def test_core_launch_is_built_only_when_a_builtin_needs_it(tmp_path):
    write_ext(tmp_path / "builtin", "core-ext", CORE_SERVER)
    with_core = discover([ExtensionRoot(tmp_path / "builtin", builtin=True)], core_version=None,
                         cache=ManifestCache())
    empty = discover([], core_version=None)

    def boom() -> str:
        raise RuntimeError("database down")

    assert asyncio.run(_core_launch(lambda: "{}", empty)) is None
    assert asyncio.run(_core_launch(boom, with_core)) is None  # logged; the app still starts
    assert asyncio.run(_core_launch(lambda: '{"a": 1}', with_core)).context == '{"a": 1}'


def test_the_server_reads_the_same_context_variable_the_core_sets():
    assert _server_module().CONTEXT_ENV == CONTEXT_ENV


# --- the extension's reports ----------------------------------------------------------------------------------

@pytest.fixture
def usage_db(tmp_path):
    path = tmp_path / "app.db"
    engine = create_engine(f"sqlite:///{path.as_posix()}")
    all_metadata().create_all(engine)
    now = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=5)
    with Session(engine) as session:
        for i in range(30):  # a long Claude Code session that resends a big context: waste to find
            session.add(AIUsage(user_id=USER, source="claude_code", external_id=f"c{i}", model="claude-opus-4-1",
                                project="C:/work/app", session_id="s1", input_tokens=150_000, output_tokens=400,
                                cost_usd=2.0, timestamp=now))
        session.add(AIUsage(user_id=USER, source=usage_sources.AGENTOS_SOURCE, external_id="1", model="m",
                            input_tokens=1000, output_tokens=100, cost_usd=0.01, timestamp=now))
        session.add(AIUsage(user_id="someone-else", source="claude_code", external_id="x", model="m",
                            input_tokens=9, output_tokens=9, cost_usd=99.0, timestamp=now))
        session.commit()
    yield f"sqlite:///{path.as_posix()}", engine
    engine.dispose()


def context_json(url: str) -> str:
    return json.dumps({"database_url": url, "user_id": USER, "timezone": "UTC", "display_name": "AgentOS",
                       "source_labels": usage_sources.SOURCE_LABELS, "usage_budgets": {"week": 100.0},
                       "claude_code": True})


def test_summary_matches_the_core_report_and_is_scoped_to_the_user(usage_db):
    url, engine = usage_db
    server = _server_module()
    data = server.UsageReports(server.UsageContext.from_json(context_json(url))).summary("week", "source")
    with Session(engine) as session:
        expected = report.summary(session, USER, "week", "source", timezone="UTC", budgets={"week": 100.0},
                                  source_labels=usage_sources.SOURCE_LABELS)
    assert data == {**expected, "claude_code": True}
    assert data["totals"]["cost_usd"] == pytest.approx(60.01)  # the other user's $99 is not there


def test_waste_matches_the_core_report(usage_db):
    url, engine = usage_db
    server = _server_module()
    data = server.UsageReports(server.UsageContext.from_json(context_json(url))).waste("week")
    with Session(engine) as session:
        expected = waste.detect_period(session, USER, "week", timezone="UTC",
                                       source_labels=usage_sources.SOURCE_LABELS)
    assert data == {**expected, "claude_code": True} and data["spent_usd"] == pytest.approx(60.01)


def test_missing_or_broken_context_is_a_clear_error():
    server = _server_module()
    with pytest.raises(server.UsageUnavailable, match="usage data is not available"):
        server.context_from_env({})
    with pytest.raises(server.UsageUnavailable):
        server.context_from_env({CONTEXT_ENV: "{not json"})


def test_unreadable_database_is_a_clear_error(tmp_path):
    server = _server_module()
    ctx = server.UsageContext(database_url=f"sqlite:///{(tmp_path / 'empty.db').as_posix()}", user_id=USER)
    with pytest.raises(server.UsageUnavailable):
        server.UsageReports(ctx).summary()  # no ai_usage table


def test_detect_period_matches_detect_over_the_period_bounds(usage_db):
    _, engine = usage_db
    now = datetime.now(UTC)
    start, end = report.period_bounds("week", now, "Europe/Berlin")
    with Session(engine) as session:
        expected = waste.detect(session, USER, start.astimezone(UTC).replace(tzinfo=None),
                                end.astimezone(UTC).replace(tzinfo=None))
        assert waste.detect_period(session, USER, "week", now=now, timezone="Europe/Berlin") == {
            "period": "week", **expected}


# --- end to end over MCP stdio ----------------------------------------------------------------------------------

def _sdk_importable_in_isolation() -> bool:
    probe = subprocess.run([sys.executable, "-c", "import mcp.server"], capture_output=True,
                           env={**os.environ, "PYTHONNOUSERSITE": "1"}, timeout=60)
    return probe.returncode == 0


@pytest.mark.skipif(not _sdk_importable_in_isolation(), reason="mcp SDK not importable by the child interpreter")
def test_the_shipped_extension_runs_on_the_core_runtime_and_answers(usage_db):
    url, _ = usage_db
    ext = next(e for e in discover([ExtensionRoot(SHIPPED, builtin=True)], core_version=None,
                                   cache=ManifestCache()).extensions if e.id == "ai-usage")
    options = SupervisorOptions(core=CoreLaunch(CoreRuntime.current(), context_json(url)))
    supervisor = Supervisor(EnvManager(), lambda _ext: {}, options=options)

    async def scenario():
        status = await supervisor.start(ext)
        try:
            assert status.state == ExtensionState.RUNNING, status.last_error
            assert set(status.tool_names) == {"usage_summary", "usage_waste"}
            result = await supervisor.call_tool("ai-usage", "usage_summary", {"period": "week"}, timeout_s=30)
            assert not result.is_error
            assert result.structured["totals"]["cost_usd"] == pytest.approx(60.01)
            bad = await supervisor.call_tool("ai-usage", "usage_summary", {"period": "year"}, timeout_s=30)
            assert bad.is_error
        finally:
            await supervisor.stop_all()

    asyncio.run(scenario())


# --- ext-run and the refresh job --------------------------------------------------------------------------------

def test_ext_run_runs_the_module_with_its_server_root_on_the_path(tmp_path):
    (tmp_path / "hello_ext").mkdir()
    (tmp_path / "hello_ext" / "__main__.py").write_text("import sys; print('ran', __name__); sys.exit(0)\n",
                                                        encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(tmp_path)}
    backend = Path(__file__).resolve().parents[1]
    out = subprocess.run([sys.executable, "-c", f"import sys; sys.path.remove({str(tmp_path)!r}) "
                          f"if {str(tmp_path)!r} in sys.path else None; from app.cli import main; "
                          f"sys.exit(main(['{EXT_RUN_COMMAND}', 'hello_ext']))"],
                         cwd=backend, env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert "ran __main__" in out.stdout


def test_refresh_job_refreshes_the_local_user(monkeypatch):
    from app.core import usage_jobs

    calls = []

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(usage_jobs.postgres, "SyncSessionLocal", FakeSession)
    monkeypatch.setattr(usage_jobs, "local_user_id", lambda session: "42")
    monkeypatch.setattr(usage_jobs.usage_sources, "refresh", lambda session, user_id: calls.append(user_id))
    job = usage_jobs.usage_refresh_job()
    asyncio.run(job.job.run())
    assert calls == ["42"] and job.name == "usage-refresh" and job.interval_s == 600.0
