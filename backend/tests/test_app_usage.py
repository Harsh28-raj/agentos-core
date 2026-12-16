"""App usage (SPEC-P6.4): the collector's interval logic, storage, the summary, the API and the built-in extension."""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.collectors import AppInterval, AppUsageCollector, CollectorsRuntime, CollectorStore, hash_title, summarize
from app.collectors.app_usage import IDLE_AFTER_S
from app.core import config, desktop
from app.core.app_usage_sources import AppUsageSources, PlatformSampler, app_usage_collector, title_key
from app.extensions.core_runtime import CONTEXT_ENV, CoreRuntime
from app.extensions.envs import EnvManager
from app.extensions.loader import ExtensionRoot, ManifestCache, discover
from app.extensions.runner import CoreLaunch
from app.extensions.supervisor import ExtensionState, Supervisor, SupervisorOptions
from app.platform import ForegroundWindow, Platform

SHIPPED = Path(__file__).resolve().parents[2] / "extensions"
LOCAL = "http://127.0.0.1:10000"
AUTH = {"Authorization": "Bearer tok"}
KEY = b"k" * 32
T0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def collector() -> AppUsageCollector:
    class Never:
        def foreground(self):
            raise AssertionError("observe() is driven directly")

        def idle_seconds(self):
            return 0.0

    return AppUsageCollector(Never(), KEY)


# --- the collector's state machine ------------------------------------------------------------------------------

def test_same_window_extends_and_a_switch_closes_at_the_switch():
    c = collector()
    assert c.observe(at(0), ("code.exe", "a.py")) is None
    assert c.observe(at(5), ("code.exe", "a.py")) is None
    closed = c.observe(at(10), ("chrome.exe", "news"))
    assert (closed.app, closed.start, closed.end) == ("code.exe", at(0), at(10))
    assert closed.title_hash == hash_title(KEY, "a.py") and "a.py" not in closed.title_hash


def test_a_new_title_in_the_same_app_is_a_new_interval():
    c = collector()
    c.observe(at(0), ("code.exe", "a.py"))
    closed = c.observe(at(5), ("code.exe", "b.py"))
    assert closed.end == at(5) and closed.title_hash == hash_title(KEY, "a.py")


def test_idle_or_no_window_closes_at_the_last_sample():
    c = collector()
    c.observe(at(0), ("code.exe", "a.py"))
    c.observe(at(5), ("code.exe", "a.py"))
    closed = c.observe(at(10), None)
    assert closed.end == at(5)
    assert c.observe(at(15), None) is None


def test_a_long_gap_does_not_count_as_use():
    c = collector()
    c.observe(at(0), ("code.exe", "a.py"))
    c.observe(at(5), ("code.exe", "a.py"))
    closed = c.observe(at(60), ("code.exe", "a.py"))  # the machine slept in between
    assert (closed.start, closed.end) == (at(0), at(5))
    assert c.close() is None  # the new interval has one sample: no time yet


def test_long_intervals_are_split_every_five_minutes():
    c = collector()
    closed = [c.observe(at(t), ("code.exe", "a.py")) for t in range(0, 305, 5)]
    done = [x for x in closed if x is not None]
    assert len(done) == 1 and done[0].start == at(0) and done[0].end == at(300)


def test_title_hashes_are_keyed():
    assert hash_title(KEY, "Inbox") == hash_title(KEY, "Inbox") != hash_title(b"o" * 32, "Inbox")
    assert len(hash_title(KEY, "Inbox")) == 16


def test_collect_treats_idle_as_away():
    class Idle:
        def foreground(self):
            return ("code.exe", "a.py")

        def idle_seconds(self):
            return IDLE_AFTER_S

    c = AppUsageCollector(Idle(), KEY, now=lambda: T0)
    assert asyncio.run(c.collect()) is None and c.close() is None


# --- summary ----------------------------------------------------------------------------------------------------

def test_summary_clips_ranks_and_splits_days_in_the_user_timezone():
    tz = ZoneInfo("Asia/Kolkata")  # UTC+5:30: 18:00 UTC is 23:30 local
    start = datetime(2026, 12, 5, 0, 0, tzinfo=tz).astimezone(UTC)
    end = datetime(2026, 12, 7, 0, 0, tzinfo=tz).astimezone(UTC)
    intervals = [
        AppInterval(datetime(2026, 12, 5, 18, 0, tzinfo=UTC), datetime(2026, 12, 5, 19, 0, tzinfo=UTC), "code.exe", "h"),
        AppInterval(datetime(2026, 12, 6, 6, 0, tzinfo=UTC), datetime(2026, 12, 6, 6, 30, tzinfo=UTC), "chrome.exe", "h"),
        AppInterval(start - timedelta(minutes=10), start + timedelta(minutes=5), "code.exe", "h"),  # clipped to 5 min
    ]
    report = summarize(intervals, start, end, tz)
    assert report["screen_time_s"] == 3600 + 1800 + 300
    assert [(a["app"], a["seconds"], a["sessions"]) for a in report["apps"]] == [("code.exe", 3900, 2),
                                                                                  ("chrome.exe", 1800, 1)]
    assert report["days"] == [{"date": "2026-12-05", "seconds": 300 + 1800}, {"date": "2026-12-06", "seconds": 1800 + 1800}]


def test_a_session_is_a_switch_to_the_app_not_every_stored_interval():
    tz, t = ZoneInfo("UTC"), datetime(2026, 12, 5, 9, 0, tzinfo=UTC)

    def at(minutes, length, app, title="h"):
        return AppInterval(t + timedelta(minutes=minutes), t + timedelta(minutes=minutes + length), app, title)

    intervals = [
        at(0, 5, "code.exe"), at(5, 5, "code.exe"), at(10, 2, "code.exe", "other tab"),  # cut every 5 min / new title
        at(12, 3, "chrome.exe"), at(15, 5, "code.exe"),                                   # switched away and back
        at(30, 5, "code.exe"),                                                            # back after a break
    ]
    report = summarize(reversed(intervals), t, t + timedelta(hours=1), tz)
    assert {a["app"]: a["sessions"] for a in report["apps"]} == {"code.exe": 3, "chrome.exe": 1}


@pytest.fixture
def store(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'collectors.db').as_posix()}")
    store = CollectorStore(engine)
    store.create_schema()
    yield store
    engine.dispose()


def test_store_round_trip_and_retention(store):
    now = datetime.now(UTC).replace(microsecond=0)
    asyncio.run(store.insert_app_intervals([AppInterval(now - timedelta(minutes=3), now - timedelta(minutes=1),
                                                        "code.exe", "abc"),
                                            AppInterval(now - timedelta(days=40), now - timedelta(days=40, seconds=-5),
                                                        "old.exe", "x")]))
    got = store.app_intervals_between(now - timedelta(hours=1), now)
    assert [(i.app, i.seconds) for i in got] == [("code.exe", 120.0)]
    assert asyncio.run(store.purge_older_than(now - timedelta(days=30))) >= 1
    assert store.app_intervals_between(now - timedelta(days=50), now)[0].app == "code.exe"


def test_sources_summarize_today_and_the_week(store):
    now = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
    asyncio.run(store.insert_app_intervals([
        AppInterval(now - timedelta(hours=1), now - timedelta(minutes=30), "code.exe", "a"),
        AppInterval(now - timedelta(days=3), now - timedelta(days=3) + timedelta(minutes=10), "chrome.exe", "b")]))
    sources = AppUsageSources(store, "UTC", now=lambda: now)
    day, week = sources.summary("day"), sources.summary("week")
    assert day["screen_time_s"] == 1800 and len(day["days"]) == 1
    assert week["screen_time_s"] == 2400 and len(week["days"]) == 7 and week["period"] == "week"
    assert AppUsageSources(store, "Not/AZone", now=lambda: now).summary("day")["timezone"] == "UTC"


def test_runtime_writes_the_open_interval_on_shutdown(store):
    times = iter([at(0), at(5), at(10)])

    class Sampler:
        def foreground(self):
            return ("code.exe", "a.py")

        def idle_seconds(self):
            return 1.0

    app_collector = AppUsageCollector(Sampler(), KEY, now=lambda: next(times))

    async def scenario():
        runtime = await CollectorsRuntime.open(store.engine, app_usage=app_collector)
        job = next(j for j in runtime.jobs() if j.name == "app.usage")
        assert job.interval_s == 5.0
        for _ in range(3):
            await job.job.run()
        await runtime.aclose()

    asyncio.run(scenario())
    got = store.app_intervals_between(T0 - timedelta(hours=1), T0 + timedelta(hours=1))
    assert [(i.app, i.start, i.end) for i in got] == [("code.exe", at(0), at(10))]


def test_host_glue_key_sampler_and_unsupported_os(tmp_path):
    key = title_key(tmp_path)
    assert len(key) == 32 and title_key(tmp_path) == key
    (tmp_path / "app-usage.key").write_bytes(b"short")
    assert title_key(tmp_path) != key and len(title_key(tmp_path)) == 32

    class Fake(Platform):
        def foreground_window(self):
            return ForegroundWindow("code.exe", "a.py")

        def idle_seconds(self):
            return 3.0

        def ensure_dirs(self):
            return tmp_path

    assert PlatformSampler(Fake()).foreground() == ("code.exe", "a.py")
    assert PlatformSampler(Platform()).foreground() is None and PlatformSampler(Platform()).idle_seconds() is None
    assert app_usage_collector(Platform()) is None and app_usage_collector(Fake()) is not None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows foreground window")
def test_windows_reads_the_foreground_app_and_idle_time():
    from app.platform import current
    window, idle = current().foreground_window(), current().idle_seconds()
    assert window is None or window.app
    assert idle >= 0


# --- API --------------------------------------------------------------------------------------------------------

def test_api_is_desktop_only(client):
    assert client.get("/api/v1/app-usage/summary").status_code == 404


def test_api_returns_the_summary_or_says_collection_is_off(client, monkeypatch, store):
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(desktop, "_local_token", "tok")
    api = TestClient(client.app, base_url=LOCAL)
    assert api.get("/api/v1/app-usage/summary").status_code == 401
    client.app.state.app_usage = None
    assert api.get("/api/v1/app-usage/summary", headers=AUTH).json()["available"] is False
    now = datetime.now(UTC)
    asyncio.run(store.insert_app_intervals([AppInterval(now - timedelta(minutes=2), now - timedelta(minutes=1),
                                                        "code.exe", "a")]))
    client.app.state.app_usage = AppUsageSources(store, "UTC")
    try:
        body = api.get("/api/v1/app-usage/summary?period=week", headers=AUTH).json()
        assert body["available"] and body["apps"][0]["app"] == "code.exe" and len(body["days"]) == 7
        assert api.get("/api/v1/app-usage/summary?period=year", headers=AUTH).status_code == 422
    finally:
        client.app.state.app_usage = None


# --- the built-in extension -------------------------------------------------------------------------------------

def _server():
    root = str(SHIPPED / "app-usage" / "server")
    if root not in sys.path:
        sys.path.insert(0, root)
    import importlib
    return importlib.import_module("app_usage_ext.server")


def test_shipped_extension_is_a_read_only_core_runtime_builtin():
    ext = next(e for e in discover([ExtensionRoot(SHIPPED, builtin=True)], core_version=None,
                                   cache=ManifestCache()).extensions if e.id == "app-usage")
    assert ext.manifest.server.uses_core_runtime and ext.manifest.read_only_tools == ("app_usage_summary",)
    server = _server()
    assert server.CONTEXT_ENV == CONTEXT_ENV
    assert server.context_from_env({CONTEXT_ENV: json.dumps({"collectors_db": "c.db"})}).timezone == "UTC"
    for environ in ({}, {CONTEXT_ENV: "{}"}, {CONTEXT_ENV: "[]"}):
        with pytest.raises(server.AppUsageUnavailable):
            server.context_from_env(environ)


def _sdk_importable_in_isolation() -> bool:
    probe = subprocess.run([sys.executable, "-c", "import mcp.server"], capture_output=True,
                           env={**os.environ, "PYTHONNOUSERSITE": "1"}, timeout=60)
    return probe.returncode == 0


@pytest.mark.skipif(not _sdk_importable_in_isolation(), reason="mcp SDK not importable by the child interpreter")
def test_the_shipped_extension_answers_over_stdio(store):
    now = datetime.now(UTC)
    asyncio.run(store.insert_app_intervals([AppInterval(now - timedelta(minutes=2), now - timedelta(minutes=1),
                                                        "code.exe", "a")]))
    ext = next(e for e in discover([ExtensionRoot(SHIPPED, builtin=True)], core_version=None,
                                   cache=ManifestCache()).extensions if e.id == "app-usage")
    context = json.dumps({"collectors_db": str(Path(store.engine.url.database)), "timezone": "UTC"})
    supervisor = Supervisor(EnvManager(), lambda _e: {},
                            options=SupervisorOptions(core=CoreLaunch(CoreRuntime.current(), context)))

    async def scenario():
        status = await supervisor.start(ext)
        try:
            assert status.state == ExtensionState.RUNNING, status.last_error
            result = await supervisor.call_tool("app-usage", "app_usage_summary", {"period": "day"}, timeout_s=60)
            assert not result.is_error, result.content
            assert result.structured["apps"][0]["app"] == "code.exe"
        finally:
            await supervisor.stop_all()

    asyncio.run(scenario())
