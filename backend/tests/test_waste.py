"""Waste detector (vision §3.5 Level 2): each detector fires on wasteful usage and stays quiet on healthy usage;
GET /api/v1/usage/waste is scoped to the caller; `orbavel usage --waste`."""
import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import cli
from app.core import config, pricing
from app.db import postgres
from app.db.models import AIUsage, all_metadata
from app.usage import waste

T0 = datetime(2026, 11, 27, 10, 0)
END = T0 + timedelta(days=1)


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'w.db'}")
    all_metadata().create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


_ids = iter(range(1, 10**7))


def row(user="1", model="claude-opus-5-5", session_id="s1", project="/code/app", inp=1000, out=200,
        read=0, write=0, ts=T0, source="claude_code"):
    cost = pricing.call_cost(model, inp, out, read, write)
    return AIUsage(user_id=user, source=source, external_id=str(next(_ids)), model=model, project=project,
                   session_id=session_id, input_tokens=inp, output_tokens=out, cache_read_tokens=read,
                   cache_write_tokens=write, cost_usd=cost, timestamp=ts)


def run(db, user="1"):
    return waste.detect(db, user, T0 - timedelta(days=1), END)


def detectors(result):
    return [i["detector"] for i in result["insights"]]


def test_bloated_session_is_flagged_with_an_upper_bound(db):
    db.add_all([row(inp=400_000, read=395_000, out=500, ts=T0 + timedelta(minutes=i)) for i in range(30)])
    db.flush()
    r = run(db)
    assert detectors(r) == ["bloated_context"]
    i = r["insights"][0]
    assert i["wasted_tokens"] == 30 * 300_000
    assert "30 requests averaging 400k input tokens" in i["evidence"] and "app" in i["title"]
    assert 0 < r["wasted_usd"] <= r["spent_usd"] and "Upper-bound" in r["note"]


def test_short_or_lean_sessions_are_not_bloated(db):
    db.add_all([row(inp=400_000, read=395_000, session_id="short") for _ in range(5)])     # too few requests
    db.add_all([row(inp=60_000, read=59_000, session_id="lean") for _ in range(40)])       # lean context
    db.flush()
    assert "bloated_context" not in detectors(run(db))


def test_low_cache_is_flagged_and_good_caching_is_not(db):
    db.add_all([row(model="claude-sonnet-5-5", session_id=None, inp=20_000, out=300) for _ in range(25)])
    db.add_all([row(model="claude-haiku-5-5", session_id=None, project="/code/other", inp=20_000, read=19_000)
                for _ in range(25)])
    db.flush()
    r = run(db)
    assert detectors(r) == ["low_cache"]
    assert "claude-sonnet-5-5" in r["insights"][0]["title"] and "0% of input came from the cache" in r["insights"][0]["evidence"]


def test_unused_cache_writes(db):
    db.add_all([row(model="claude-sonnet-5-5", inp=60_000, write=55_000, read=0, out=100, session_id="w")
                for _ in range(3)])
    db.flush()
    r = run(db)
    assert "unused_cache_writes" in detectors(r)


def test_reused_cache_writes_are_fine(db):
    db.add(row(inp=60_000, write=55_000, session_id="w"))
    db.add_all([row(inp=60_000, read=55_000, session_id="w") for _ in range(10)])
    db.flush()
    assert "unused_cache_writes" not in detectors(run(db))


def test_big_model_small_job_compares_with_the_cheaper_model(db):
    db.add_all([row(inp=2_000, out=40, session_id=None) for _ in range(12)])
    db.flush()
    r = run(db)
    assert detectors(r) == ["big_model_small_job"]
    i = r["insights"][0]
    assert "claude-haiku-5-5" in i["fix"]
    opus = 12 * pricing.call_cost("claude-opus-5-5", 2_000, 40)
    haiku = 12 * pricing.call_cost("claude-haiku-5-5", 2_000, 40)
    assert i["wasted_usd"] == pytest.approx(opus - haiku, abs=0.01)


def test_small_jobs_on_a_model_without_a_cheaper_option_are_ignored(db):
    db.add_all([row(model="claude-haiku-5-5", inp=2_000, out=40, session_id=None) for _ in range(20)])
    db.flush()
    assert run(db)["insights"] == []


def test_healthy_usage_reports_nothing(db):
    db.add_all([row(inp=50_000, read=48_000, out=800, ts=T0 + timedelta(minutes=i)) for i in range(30)])
    db.flush()
    r = run(db)
    assert r["insights"] == [] and r["wasted_usd"] == 0 and r["spent_usd"] > 0


def test_insights_are_sorted_limited_and_scoped(db):
    for s in range(12):
        db.add_all([row(session_id=f"s{s}", inp=200_000 + s * 20_000, read=190_000, ts=T0 + timedelta(minutes=i))
                    for i in range(25)])
    db.add_all([row(user="2", inp=900_000, read=890_000, session_id="other") for _ in range(30)])
    db.flush()
    r = waste.detect(db, "1", T0 - timedelta(days=1), END, limit=5)
    usd = [i["wasted_usd"] for i in r["insights"]]
    assert len(usd) == 5 and usd == sorted(usd, reverse=True) and r["more"] == 7
    assert all("other" not in i["scope"] for i in r["insights"])


def test_waste_endpoint_is_scoped_and_validated(client, make_user):
    alice, bob = make_user(), make_user()
    now = datetime.now(UTC).replace(tzinfo=None)
    with postgres.SyncSessionLocal() as s:
        s.add_all([row(user=alice["id"], inp=2_000, out=40, session_id=None, ts=now - timedelta(minutes=5))
                   for _ in range(12)])
        s.add_all([row(user=bob["id"], inp=500_000, read=490_000, ts=now - timedelta(minutes=5)) for _ in range(30)])
        s.commit()
    res = client.get("/api/v1/usage/waste?period=month", headers=alice["headers"])
    assert res.status_code == 200
    data = res.json()
    assert [i["detector"] for i in data["insights"]] == ["big_model_small_job"]
    assert data["claude_code"] is False
    assert client.get("/api/v1/usage/waste").status_code == 401
    assert client.get("/api/v1/usage/waste?period=year", headers=alice["headers"]).status_code == 422


def test_cli_waste_flag(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(config, "CLAUDE_CODE_DIR", tmp_path / "none")
    assert cli.main(["usage", "--waste", "--period", "month", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert set(data) >= {"insights", "wasted_usd", "spent_usd", "share", "note"}
    assert cli.main(["usage", "--waste"]) == 0
    assert "Where you could save" in capsys.readouterr().out
