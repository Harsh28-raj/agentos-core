"""Usage insights (vision §6.2, D-29): periods in the user's timezone, breakdowns, cache savings, forecast, budgets,
GET /api/v1/usage/summary (scoped to the caller) and `orbavel usage`."""
import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import cli
from app.core import config, pricing, usage_sources
from app.db import postgres
from app.db.models import AIUsage, TurnMetric, all_metadata
from app.usage import report

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)  # a Friday


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'usage.db'}")
    all_metadata().create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def utc(monkeypatch):
    monkeypatch.setattr(config, "DEFAULT_TIMEZONE", "UTC")


_ids = iter(range(1, 10**6))


def usage(user="1", ts=NOW - timedelta(hours=1), source="claude_code", model="claude-opus-5-5", project="E:\\work\\app",
          inp=1000, out=100, cache_read=0, cost=0.01):
    return AIUsage(user_id=user, source=source, external_id=str(next(_ids)), model=model, project=project,
                   input_tokens=inp, output_tokens=out, cache_read_tokens=cache_read, cache_write_tokens=0,
                   cost_usd=cost, timestamp=ts.astimezone(UTC).replace(tzinfo=None))


# ---------------------------------------------------------------- periods

def test_week_starts_on_monday_and_month_on_the_first(utc):
    start, end = report.period_bounds("week", NOW, config.DEFAULT_TIMEZONE)
    assert (start.date().isoformat(), end.date().isoformat()) == ("2026-11-23", "2026-11-30")
    start, end = report.period_bounds("month", NOW, config.DEFAULT_TIMEZONE)
    assert (start.date().isoformat(), end.date().isoformat()) == ("2026-11-01", "2026-12-01")
    start, end = report.period_bounds("day", NOW, config.DEFAULT_TIMEZONE)
    assert end - start == timedelta(days=1)


def test_periods_follow_the_users_timezone(monkeypatch, db):
    monkeypatch.setattr(config, "DEFAULT_TIMEZONE", "Asia/Kolkata")  # UTC+5:30
    late = datetime(2026, 11, 26, 20, 0, tzinfo=UTC)  # already 01:30 on the 27th in India
    db.add(usage(ts=late))
    db.flush()
    data = usage_sources.summary(db, "1", "day", "day", now=NOW)
    assert data["totals"]["requests"] == 1
    assert [r["key"] for r in data["breakdown"]] == ["2026-11-27"]


def test_december_has_a_correct_month_end(utc):
    start, end = report.period_bounds("month", datetime(2026, 12, 15, tzinfo=UTC), config.DEFAULT_TIMEZONE)
    assert end.date().isoformat() == "2027-01-01"


def test_unknown_period_or_group_is_rejected(db):
    with pytest.raises(ValueError):
        report.period_bounds("year", NOW)
    with pytest.raises(ValueError):
        usage_sources.summary(db, "1", "week", "colour", now=NOW)


# ---------------------------------------------------------------- summary

def test_totals_breakdowns_and_scoping(utc, db):
    db.add_all([
        usage(cost=1.0), usage(cost=2.0, project="/home/me/site"),
        usage(source="agentos", model="qwen/qwen3.8-27b", project=None, cost=0.5),
        usage(model="mystery-model", cost=None),
        usage(user="2", cost=100.0),                                  # another user
        usage(ts=NOW - timedelta(days=10), cost=50.0),                # before this week
    ])
    db.flush()
    data = usage_sources.summary(db, "1", "week", "source", now=NOW)
    t = data["totals"]
    assert t["requests"] == 4 and t["cost_usd"] == pytest.approx(3.5) and t["unpriced_requests"] == 1
    assert [(r["key"], r["cost_usd"]) for r in data["breakdown"]] == [("Claude Code", 3.0), ("Orbavel", 0.5)]

    by_project = usage_sources.summary(db, "1", "week", "project", now=NOW)["breakdown"]
    assert [r["key"] for r in by_project] == ["site", "app", "Orbavel"]   # last path part; Orbavel has no project

    by_model = {r["key"] for r in usage_sources.summary(db, "1", "week", "model", now=NOW)["breakdown"]}
    assert by_model == {"claude-opus-5-5", "qwen/qwen3.8-27b", "mystery-model"}


def test_day_breakdown_lists_every_day_so_far(utc, db):
    db.add(usage(ts=datetime(2026, 11, 24, 9, tzinfo=UTC)))
    db.flush()
    days = usage_sources.summary(db, "1", "week", "day", now=NOW)["breakdown"]
    assert [d["key"] for d in days] == ["2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27"]
    assert [d["requests"] for d in days] == [0, 1, 0, 0, 0]


def test_cache_savings_use_the_cache_read_price(utc, db):
    db.add(usage(cache_read=1_000_000))
    db.flush()
    p = pricing.prices()["claude-opus-5-5"]
    saved = usage_sources.summary(db, "1", "week", now=NOW)["totals"]["cache_savings_usd"]
    assert saved == pytest.approx(p["input"] - p["cache_read"])


def test_forecast_is_linear_to_the_end_of_the_period(utc, db):
    db.add(usage(cost=10.0))
    db.flush()
    data = usage_sources.summary(db, "1", "week", now=NOW)  # Friday noon = 4.5 of 7 days elapsed
    assert data["forecast_cost_usd"] == pytest.approx(10.0 * 7 / 4.5, abs=0.01)


def test_no_forecast_right_after_the_period_starts(utc, db):
    db.add(usage(ts=datetime(2026, 11, 23, 0, 1, tzinfo=UTC)))
    db.flush()
    assert usage_sources.summary(db, "1", "week", now=datetime(2026, 11, 23, 0, 5, tzinfo=UTC))["forecast_cost_usd"] is None


@pytest.mark.parametrize("spent,status", [(5.0, "ok"), (8.0, "warning"), (10.0, "over"), (12.0, "over")])
def test_budget_status(monkeypatch, utc, db, spent, status):
    monkeypatch.setattr(config, "USAGE_BUDGET_WEEKLY_USD", 10.0)
    db.add(usage(cost=spent))
    db.flush()
    budget = usage_sources.summary(db, "1", "week", now=NOW)["budget"]
    assert budget["status"] == status and budget["limit_usd"] == 10.0
    assert budget["percent"] == pytest.approx(spent * 10)


def test_budget_off_by_default_and_never_for_a_day(utc, db):
    assert usage_sources.summary(db, "1", "week", now=NOW)["budget"] is None
    assert usage_sources.summary(db, "1", "day", now=NOW)["budget"] is None


def test_text_output(monkeypatch, utc, db):
    monkeypatch.setattr(config, "USAGE_BUDGET_WEEKLY_USD", 5.0)
    db.add_all([usage(cost=4.5, cache_read=10_000), usage(model="mystery", cost=None)])
    db.flush()
    text = usage_sources.format_text(usage_sources.summary(db, "1", "week", "model", now=NOW))
    assert text.splitlines()[0] == "AI usage this week (Mon 23 Nov - Sun 29 Nov, UTC)"
    assert "Cost $4.50 (API-equivalent)" in text and "Requests 2" in text
    assert "Budget $4.50 of $5.00 (90%) - warning: over 80%" in text
    assert "1 requests used models without a price" in text
    assert "claude-opus-5-5" in text and "Forecast for week" in text


def test_text_output_when_empty(utc, db):
    text = usage_sources.format_text(usage_sources.summary(db, "1", "week", now=NOW))
    assert "No usage recorded yet." in text


# ---------------------------------------------------------------- API

def test_summary_endpoint_is_scoped_to_the_caller(client, make_user):
    alice, bob = make_user(), make_user()
    now = datetime.now(UTC)
    with postgres.SyncSessionLocal() as s:
        s.add_all([usage(user=alice["id"], ts=now - timedelta(minutes=5), cost=1.25),
                   usage(user=bob["id"], ts=now - timedelta(minutes=5), cost=9.0)])
        s.commit()
    res = client.get("/api/v1/usage/summary?period=month&by=model", headers=alice["headers"])
    assert res.status_code == 200
    data = res.json()
    assert data["totals"]["cost_usd"] == pytest.approx(1.25)
    assert [r["key"] for r in data["breakdown"]] == ["claude-opus-5-5"]
    assert data["claude_code"] is False      # server mode never reads Claude Code logs
    assert "API-equivalent" in data["cost_basis"]


def test_summary_endpoint_validates_and_requires_auth(client, make_user):
    assert client.get("/api/v1/usage/summary").status_code == 401
    user = make_user()
    assert client.get("/api/v1/usage/summary?period=year", headers=user["headers"]).status_code == 422
    assert client.get("/api/v1/usage/summary?by=colour", headers=user["headers"]).status_code == 422


def test_summary_endpoint_includes_orbavel_turns(client, make_user):
    user, other = make_user(), make_user()
    with postgres.SyncSessionLocal() as s:
        s.add_all([TurnMetric(user_id=user["id"], thread_id="t", latency_ms=1, input_tokens=300, output_tokens=30,
                              tools=0, models="qwen/qwen3.8-27b", cost_usd=0.002, status="done"),
                   TurnMetric(user_id=other["id"], thread_id="t", latency_ms=1, input_tokens=999, output_tokens=9,
                              tools=0, models="qwen/qwen3.8-27b", cost_usd=0.5, status="done")])
        s.commit()
    data = client.get("/api/v1/usage/summary?period=day", headers=user["headers"]).json()
    assert [(r["key"], r["input_tokens"]) for r in data["breakdown"]] == [("Orbavel", 300)]
    assert data["totals"]["cost_usd"] == pytest.approx(0.002)
    again = client.get("/api/v1/usage/summary?period=day", headers=user["headers"]).json()
    assert again["totals"]["requests"] == 1  # synced once, not on every request


# ---------------------------------------------------------------- CLI

def test_cli_usage_reads_claude_code_in_desktop_mode(monkeypatch, tmp_path, capsys):
    log = tmp_path / "projects" / "p" / "s.jsonl"
    log.parent.mkdir(parents=True)
    ts = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    log.write_text(json.dumps({"type": "assistant", "timestamp": ts, "sessionId": "s", "cwd": "/x/proj",
                               "message": {"id": "cli-msg-1", "model": "claude-opus-5-5",
                                           "usage": {"input_tokens": 5, "output_tokens": 50}}}) + "\n",
                   encoding="utf-8")
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(config, "CLAUDE_CODE_DIR", tmp_path / "projects")
    assert cli.main(["usage", "--period", "month", "--by", "project", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["claude_code"] is True
    assert any(r["key"] == "proj" and r["requests"] == 1 for r in data["breakdown"])

    assert cli.main(["usage", "--period", "month"]) == 0
    assert "AI usage this month" in capsys.readouterr().out


def test_cli_usage_refuses_server_mode(monkeypatch, capsys):
    monkeypatch.setattr(config, "DESKTOP", False)
    assert cli.main(["usage"]) == 2
    assert "ORBAVEL_MODE=desktop" in capsys.readouterr().err
