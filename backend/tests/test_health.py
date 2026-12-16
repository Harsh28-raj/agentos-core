"""Laptop health (SPEC-P2.5): the rules, the report, the glue over collectors.db, the API, the Windows facts and the
Health built-in extension."""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.collectors import CollectorStore
from app.collectors.models import DiskUsage, ProcessSnapshot, ProcessUsage, SystemSample
from app.core import config, desktop
from app.core.health_sources import FACTS_TTL_S, HealthSources
from app.extensions.core_runtime import CONTEXT_ENV, CoreRuntime
from app.extensions.envs import EnvManager
from app.extensions.loader import ExtensionRoot, ManifestCache, discover
from app.extensions.runner import CoreLaunch
from app.extensions.supervisor import ExtensionState, Supervisor, SupervisorOptions
from app.health import HealthInputs, build_report, rules
from app.platform import Platform, Unsupported
from app.platform.windows import is_disabled_flag, parse_battery_report

REPO = Path(__file__).resolve().parents[2]
SHIPPED = REPO / "extensions"
NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
GIB = 2**30


def sample(minutes_ago: float = 0, ram: float = 50.0, disk: float = 50.0) -> SystemSample:
    return SystemSample(ts=NOW - timedelta(minutes=minutes_ago), cpu_percent=10.0, ram_percent=ram,
                        ram_used_bytes=8 * GIB, ram_total_bytes=16 * GIB,
                        disks=(DiskUsage("C:\\", 500 * GIB, int(500 * GIB * disk / 100), disk),),
                        battery_percent=80.0, battery_plugged=True)


def scan(minutes_ago: float, *processes: tuple[int, str, float]) -> ProcessSnapshot:
    return ProcessSnapshot(ts=NOW - timedelta(minutes=minutes_ago),
                           processes=tuple(ProcessUsage(pid, name, cpu, 100 * 2**20) for pid, name, cpu in processes))


# --- rules ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("percent, severity", [(89.9, None), (90.0, "warning"), (96.0, "critical")])
def test_disk_full_thresholds(percent, severity):
    found = rules.disks_full(sample(disk=percent))
    assert [f.severity.value for f in found] == ([severity] if severity else [])


def test_ram_must_be_high_on_average_for_the_window_not_one_spike():
    sustained = [sample(minutes_ago=i * 0.5, ram=93) for i in range(12)]
    assert rules.ram_high(sustained)[0].rule == "ram_high"
    spike = [sample(minutes_ago=i * 0.5, ram=99 if i == 0 else 40) for i in range(12)]
    assert rules.ram_high(spike) == []
    assert rules.ram_high(sustained[:5]) == []  # too few samples to call it sustained
    old = [sample(minutes_ago=20 + i, ram=99) for i in range(12)] + [sample(ram=40)]
    assert rules.ram_high(old) == []  # outside the 15-minute window


def test_cpu_hog_needs_five_minutes_above_the_threshold_by_the_same_process():
    hog = [scan(10, (7, "miner.exe", 60)), scan(5, (7, "miner.exe", 55)), scan(0, (7, "miner.exe", 70))]
    found = rules.cpu_hogs(hog)
    assert [f.title for f in found] == ["miner.exe is using a lot of CPU"] and "10 minutes" in found[0].evidence
    assert rules.cpu_hogs([scan(4, (7, "build.exe", 90)), scan(0, (7, "build.exe", 90))]) == []  # 4 min only
    assert rules.cpu_hogs([scan(10, (7, "a.exe", 90)), scan(5, (7, "a.exe", 10)), scan(0, (7, "a.exe", 90))]) == []
    assert rules.cpu_hogs([scan(10, (7, "a.exe", 90)), scan(0, (8, "a.exe", 90))]) == []  # another process
    assert rules.cpu_hogs([scan(0, (7, "a.exe", 90))]) == []


def test_startup_and_battery_rules():
    assert rules.startup_heavy([f"app{i}" for i in range(8)]) == []
    assert rules.startup_heavy([f"app{i}" for i in range(9)])[0].severity == rules.Severity.INFO
    assert rules.startup_heavy(None) == []
    assert rules.battery_worn(80.0) == [] and rules.battery_worn(None) == []
    assert "72%" in rules.battery_worn(72.0)[0].title


# --- report ---------------------------------------------------------------------------------------------------

def test_report_without_samples_is_unknown():
    data = build_report(HealthInputs(now=NOW))
    assert data["status"] == "unknown" and data["metrics"] is None and data["findings"] == []


def test_report_status_is_the_worst_finding_and_lists_worst_first():
    data = build_report(HealthInputs(now=NOW, samples=[sample(disk=97)], startup_apps=[f"a{i}" for i in range(10)],
                                     battery_health_percent=70.0))
    assert data["status"] == "critical"
    assert [f["severity"] for f in data["findings"]] == ["critical", "warning", "info"]
    assert data["metrics"]["disks"][0]["percent"] == 97 and data["metrics"]["battery_health_percent"] == 70.0


def test_report_with_only_info_findings_is_ok_and_shows_top_processes():
    data = build_report(HealthInputs(now=NOW, samples=[sample()], snapshots=[scan(0, (1, "a", 5), (2, "b", 30))],
                                     startup_apps=[f"a{i}" for i in range(10)]))
    assert data["status"] == "ok"
    assert [p["name"] for p in data["top_processes"]] == ["b", "a"]


# --- glue over collectors.db ------------------------------------------------------------------------------------

class FakePlatform(Platform):
    name = "fake"

    def __init__(self, apps=("a",), battery=95.0):
        self.calls = 0
        self._apps, self._battery = apps, battery

    def startup_apps(self):
        self.calls += 1
        return list(self._apps) if self._apps is not None else Unsupported("startup apps", self.name)

    def battery_health(self):
        return self._battery if self._battery is not None else Unsupported("battery health", self.name)


@pytest.fixture
def store(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'collectors.db').as_posix()}")
    store = CollectorStore(engine)
    store.create_schema()
    asyncio.run(store.insert_system_samples([sample(minutes_ago=1, disk=92), sample(minutes_ago=90, disk=10)]))
    asyncio.run(store.insert_process_snapshots([scan(1, (3, "x.exe", 12))]))
    yield store
    engine.dispose()


def test_sources_read_recent_collector_data_and_cache_os_facts(store):
    clock = [0.0]
    platform = FakePlatform()
    sources = HealthSources(store, platform, now=lambda: NOW, monotonic=lambda: clock[0])
    data = sources.report()
    assert data["status"] == "warning" and data["findings"][0]["rule"] == "disk_full"
    assert data["top_processes"][0]["name"] == "x.exe" and data["startup_apps"] == ["a"]
    sources.report()
    assert platform.calls == 1  # cached
    clock[0] = FACTS_TTL_S + 1
    sources.report()
    assert platform.calls == 2


def test_unsupported_os_facts_become_none(store):
    data = HealthSources(store, FakePlatform(apps=None, battery=None), now=lambda: NOW).report()
    assert data["startup_apps"] is None and data["metrics"]["battery_health_percent"] is None


# --- API ------------------------------------------------------------------------------------------------------

LOCAL = "http://127.0.0.1:10000"
AUTH = {"Authorization": "Bearer tok"}


def test_api_is_desktop_only(client):
    assert client.get("/api/v1/health/report").status_code == 404


def test_api_returns_the_report_or_says_collection_is_off(client, monkeypatch, store):
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(desktop, "_local_token", "tok")
    api = TestClient(client.app, base_url=LOCAL)
    assert api.get("/api/v1/health/report").status_code == 401
    client.app.state.health = None
    assert api.get("/api/v1/health/report", headers=AUTH).json()["reason"] == "Background collection is off."
    client.app.state.health = HealthSources(store, FakePlatform(), now=lambda: NOW)
    try:
        body = api.get("/api/v1/health/report", headers=AUTH).json()
    finally:
        client.app.state.health = None
    assert body["status"] == "warning" and body["metrics"]["ram_total_bytes"] == 16 * GIB


# --- Windows facts --------------------------------------------------------------------------------------------

BATTERY_XML = """<?xml version="1.0"?>
<BatteryReport xmlns="http://schemas.microsoft.com/battery/2012">
  <Batteries>
    <Battery><Id>A</Id><DesignCapacity>50000</DesignCapacity><FullChargeCapacity>40000</FullChargeCapacity></Battery>
    <Battery><Id>B</Id><DesignCapacity>10000</DesignCapacity><FullChargeCapacity>8000</FullChargeCapacity></Battery>
  </Batteries>
  <History><Entry><DesignCapacity>1</DesignCapacity></Entry></History>
</BatteryReport>"""


def test_battery_report_parsing():
    assert parse_battery_report(BATTERY_XML) == 80.0
    assert parse_battery_report("<BatteryReport><Batteries/></BatteryReport>") is None  # desktop PC
    assert parse_battery_report("not xml") is None


def test_startup_approved_flags():
    assert not is_disabled_flag(bytes([2, 0, 0])) and not is_disabled_flag(bytes([6]))
    assert is_disabled_flag(bytes([3, 0])) and is_disabled_flag(bytes([7]))
    assert not is_disabled_flag(b"")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows registry")
def test_startup_apps_reads_this_machine():
    from app.platform.windows import WindowsPlatform

    apps = WindowsPlatform().startup_apps()
    assert isinstance(apps, list) and all(isinstance(a, str) and a for a in apps)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows registry")
def test_startup_apps_include_32_bit_entries_and_respect_each_views_switch(monkeypatch, tmp_path):
    import winreg

    from app.platform import windows

    runs = {(winreg.HKEY_CURRENT_USER, windows.RUN_KEY): ["Teams", "Steam"],
            (winreg.HKEY_LOCAL_MACHINE, windows.RUN_KEY): ["RtkAudUService"],
            (winreg.HKEY_LOCAL_MACHINE, windows.RUN32_KEY): ["Old32", "Off32"]}
    off = {(winreg.HKEY_CURRENT_USER, windows.APPROVED_RUN_KEY): {"Steam"},
           (winreg.HKEY_LOCAL_MACHINE, windows.APPROVED_RUN32_KEY): {"Off32"}}
    monkeypatch.setattr(windows, "_value_names", lambda hive, key: runs.get((hive, key), []))
    monkeypatch.setattr(windows, "_disabled", lambda hive, key: off.get((hive, key), set()))
    monkeypatch.setattr(windows, "_startup_folders", lambda: [tmp_path])
    assert windows.WindowsPlatform().startup_apps() == ["Old32", "RtkAudUService", "Teams"]


# --- the extension --------------------------------------------------------------------------------------------

def _health_server():
    root = str(SHIPPED / "health" / "server")
    if root not in sys.path:
        sys.path.insert(0, root)
    import importlib
    return importlib.import_module("health_ext.server")


def test_shipped_health_extension_is_a_read_only_core_runtime_builtin():
    result = discover([ExtensionRoot(SHIPPED, builtin=True)], core_version=None, cache=ManifestCache())
    ext = next(e for e in result.extensions if e.id == "health")
    assert ext.manifest.server.uses_core_runtime and ext.manifest.read_only_tools == ("health_report",)
    assert _health_server().CONTEXT_ENV == CONTEXT_ENV


def test_extension_needs_the_collectors_path_from_the_context():
    server = _health_server()
    assert server.collectors_db_from_env({CONTEXT_ENV: json.dumps({"collectors_db": "C:/x.db"})}) == "C:/x.db"
    for environ in ({}, {CONTEXT_ENV: "{}"}, {CONTEXT_ENV: "nope"}):
        with pytest.raises(server.HealthUnavailable):
            server.collectors_db_from_env(environ)


@pytest.mark.parametrize("module, root", [("health_ext.server", "health"), ("ai_usage_ext.server", "ai-usage"),
                                          ("search_ext.server", "search"), ("app_usage_ext.server", "app-usage"),
                                          ("calendar_ext.server", "calendar"), ("mail_ext.server", "mail"),
                                          ("watches_ext.server", "watches")])
def test_core_runtime_servers_never_load_the_app_config(module, root):
    """D-46: importing app.core.config would pull keychain secrets (the AI key) into the extension process."""
    code = (f"import sys; import {module} as m; m.build_server(lambda: None); "
            "bad = [n for n in ('app.core.config', 'app.core.desktop', 'app.ai') if n in sys.modules]; "
            "print(bad); sys.exit(1 if bad else 0)")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(SHIPPED / root / "server"),
                                                         str(Path(__file__).resolve().parents[1])])}
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr


def _sdk_importable_in_isolation() -> bool:
    probe = subprocess.run([sys.executable, "-c", "import mcp.server"], capture_output=True,
                           env={**os.environ, "PYTHONNOUSERSITE": "1"}, timeout=60)
    return probe.returncode == 0


@pytest.mark.skipif(not _sdk_importable_in_isolation(), reason="mcp SDK not importable by the child interpreter")
def test_the_shipped_health_extension_answers_over_stdio(store, tmp_path):
    ext = next(e for e in discover([ExtensionRoot(SHIPPED, builtin=True)], core_version=None,
                                   cache=ManifestCache()).extensions if e.id == "health")
    asyncio.run(store.insert_system_samples([replace(sample(), ts=datetime.now(UTC))]))
    db = str(Path(store.engine.url.database))
    context = json.dumps({"collectors_db": db})
    supervisor = Supervisor(EnvManager(), lambda _e: {},
                            options=SupervisorOptions(core=CoreLaunch(CoreRuntime.current(), context)))

    async def scenario():
        status = await supervisor.start(ext)
        try:
            assert status.state == ExtensionState.RUNNING, status.last_error
            result = await supervisor.call_tool("health", "health_report", {}, timeout_s=60)
            assert not result.is_error, result.content
            assert result.structured["metrics"]["disks"][0]["mount"] == "C:\\"
        finally:
            await supervisor.stop_all()

    asyncio.run(scenario())
