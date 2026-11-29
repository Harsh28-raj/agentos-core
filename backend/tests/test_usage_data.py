"""AI usage tracker data (vision §6.2, D-6, D-28): the ai_usage table, the AgentOS sync and the Claude Code import.
Uses a throwaway SQLite file per test and fake Claude Code logs; never reads the real ~/.claude."""
import json
from datetime import datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core import config, pricing, usage_sources
from app.core.usage_sources import AGENTOS_SOURCE as AGENTOS
from app.core.usage_sources import sync_agentos
from app.db.models import AIUsage, AIUsageFile, TurnMetric, all_metadata
from app.usage.claude_code import import_claude_code, parse_lines
from app.usage.store import CLAUDE_CODE


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'usage.db'}")
    all_metadata().create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


SECRET = "my secret prompt about the merger"


def assistant(msg_id, output=100, model="claude-opus-5-5", ts="2026-11-27T10:00:00.000Z", **usage):
    u = {"input_tokens": 10, "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 200,
         "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 200},
         "output_tokens": output}
    u.update(usage)
    return {"type": "assistant", "timestamp": ts, "sessionId": "sess-1", "cwd": "E:\\proj",
            "requestId": f"req-{msg_id}", "uuid": f"u-{msg_id}-{output}",
            "message": {"id": msg_id, "model": model, "role": "assistant", "usage": u,
                        "content": [{"type": "text", "text": SECRET}]}}


def user_line():
    return {"type": "user", "timestamp": "2026-11-27T09:59:00Z", "message": {"role": "user", "content": SECRET}}


def write_log(path, entries, mode="w"):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open(mode, encoding="utf-8", newline="\n") as f:
        for e in entries:
            f.write(json.dumps(e) + "\n")


# ---------------------------------------------------------------- parsing

def test_parse_keeps_usage_fields_only_and_prices_the_call():
    rows = parse_lines((json.dumps(user_line()) + "\n" + json.dumps(assistant("msg_1")) + "\n").encode())
    assert len(rows) == 1
    row = rows[0]
    assert set(row) == {"external_id", "model", "project", "session_id", "input_tokens", "output_tokens",
                        "cache_read_tokens", "cache_write_tokens", "cost_usd", "timestamp"}
    assert SECRET not in json.dumps(row, default=str)
    assert row["input_tokens"] == 10 + 1000 + 200          # cached tokens counted inside input, like turn_metrics
    assert row["cache_read_tokens"] == 1000 and row["cache_write_tokens"] == 200
    assert row["timestamp"] == datetime(2026, 11, 27, 10, 0, 0)
    p = pricing.prices()["claude-opus-5-5"]
    expected = (10 * p["input"] + 1000 * p["cache_read"] + 200 * p["cache_write_1h"] + 100 * p["output"]) / 1e6
    assert row["cost_usd"] == pytest.approx(expected)


@pytest.mark.parametrize("entry", [
    {**assistant("m"), "isApiErrorMessage": True},
    assistant("m", model="<synthetic>"),
    {**assistant("m"), "timestamp": "not a date"},
    {"type": "assistant", "message": {"id": "m", "model": "claude-opus-5-5"}},  # no usage
])
def test_parse_skips_lines_that_are_not_billed_api_replies(entry):
    assert parse_lines((json.dumps(entry) + "\n").encode()) == []


def test_parse_survives_garbage_lines():
    data = b"not json\n{\"usage\": broken\n" + (json.dumps(assistant("ok")) + "\n").encode()
    assert [r["external_id"] for r in parse_lines(data)] == ["ok"]


def test_unknown_model_has_no_cost():
    [row] = parse_lines((json.dumps(assistant("m", model="claude-future-9")) + "\n").encode())
    assert row["cost_usd"] is None


def test_one_hour_cache_writes_cost_more_than_five_minute_ones():
    five = pricing.call_cost("claude-opus-5-5", 1000, 0, 0, 1000, 0)
    hour = pricing.call_cost("claude-opus-5-5", 1000, 0, 0, 1000, 1000)
    assert hour > five > pricing.call_cost("claude-opus-5-5", 1000, 0, 1000, 0)


# ---------------------------------------------------------------- import

def test_streamed_reply_is_counted_once_with_final_tokens(db, tmp_path):
    root = tmp_path / "projects"
    write_log(root / "p" / "s.jsonl", [assistant("msg_1", output=5), assistant("msg_1", output=50),
                                       assistant("msg_1", output=120), assistant("msg_2", output=7)])
    res = import_claude_code(db, "1", root)
    rows = {r.external_id: r for r in db.execute(select(AIUsage)).scalars()}
    assert res.inserted == 2 and len(rows) == 2
    assert rows["msg_1"].output_tokens == 120
    assert rows["msg_1"].source == CLAUDE_CODE and rows["msg_1"].user_id == "1"
    assert rows["msg_1"].project == "E:\\proj" and rows["msg_1"].session_id == "sess-1"


def test_import_is_incremental_and_updates_a_reply_split_across_runs(db, tmp_path):
    log = tmp_path / "projects" / "p" / "s.jsonl"
    write_log(log, [assistant("msg_1", output=5)])
    assert import_claude_code(db, "1", log.parent.parent).inserted == 1

    assert import_claude_code(db, "1", log.parent.parent).files == 0  # nothing new: file skipped

    write_log(log, [assistant("msg_1", output=80), assistant("msg_2")], mode="a")
    res = import_claude_code(db, "1", log.parent.parent)
    assert (res.inserted, res.updated) == (1, 1)
    assert db.execute(select(AIUsage).where(AIUsage.external_id == "msg_1")).scalar_one().output_tokens == 80
    cursor = db.execute(select(AIUsageFile)).scalar_one()
    assert cursor.bytes_read == log.stat().st_size


def test_partial_last_line_waits_for_the_next_import(db, tmp_path):
    log = tmp_path / "projects" / "p" / "s.jsonl"
    log.parent.mkdir(parents=True)
    full, partial = json.dumps(assistant("msg_1")), json.dumps(assistant("msg_2"))
    log.write_text(full + "\n" + partial[:40], encoding="utf-8", newline="\n")
    assert import_claude_code(db, "1", log.parent.parent).inserted == 1
    with log.open("a", encoding="utf-8", newline="\n") as f:
        f.write(partial[40:] + "\n")
    assert import_claude_code(db, "1", log.parent.parent).inserted == 1
    assert db.query(AIUsage).count() == 2


def test_truncated_file_is_reread_without_duplicates(db, tmp_path):
    log = tmp_path / "projects" / "p" / "s.jsonl"
    write_log(log, [assistant("msg_1"), assistant("msg_2"), assistant("msg_3")])
    import_claude_code(db, "1", log.parent.parent)
    write_log(log, [assistant("msg_1")])  # rewritten shorter
    import_claude_code(db, "1", log.parent.parent)
    assert db.query(AIUsage).count() == 3


def test_missing_folder_is_not_an_error(db, tmp_path):
    res = import_claude_code(db, "1", tmp_path / "nope")
    assert (res.files, res.inserted) == (0, 0)


def test_rows_are_scoped_per_user(db, tmp_path):
    root = tmp_path / "projects"
    write_log(root / "p" / "s.jsonl", [assistant("msg_1")])
    import_claude_code(db, "1", root)
    import_claude_code(db, "2", root)
    assert sorted(r.user_id for r in db.execute(select(AIUsage)).scalars()) == ["1", "2"]


def test_claude_code_import_is_desktop_only(monkeypatch):
    monkeypatch.setattr(config, "DESKTOP", False)
    assert not usage_sources.claude_code_enabled()
    monkeypatch.setattr(config, "DESKTOP", True)
    assert usage_sources.claude_code_enabled()


# ---------------------------------------------------------------- AgentOS source

def _turn(user, inp, out, cost=0.01, models="qwen/qwen3.8-27b"):
    return TurnMetric(user_id=user, thread_id="t", latency_ms=1, input_tokens=inp, output_tokens=out, tools=0,
                      models=models, cache_read_tokens=0, cache_write_tokens=0, cost_usd=cost, status="done",
                      created_at=datetime(2026, 11, 27, 12, 0))


def test_sync_agentos_copies_new_turns_once(db):
    db.add_all([_turn("1", 100, 20), _turn("2", 50, 5), _turn("1", 0, 0)])  # last one never reached a model
    db.flush()
    assert sync_agentos(db) == 2
    assert sync_agentos(db) == 0
    db.add(_turn("1", 30, 3, models="qwen/qwen3.8-27b,openai/gpt-oss-20b"))
    db.flush()
    assert sync_agentos(db) == 1
    rows = db.execute(select(AIUsage).where(AIUsage.source == AGENTOS).order_by(AIUsage.id)).scalars().all()
    assert [(r.user_id, r.input_tokens) for r in rows] == [("1", 100), ("2", 50), ("1", 30)]
    assert rows[-1].model == "qwen/qwen3.8-27b,openai/gpt-oss-20b" and rows[0].cost_usd == 0.01


def test_agentos_and_claude_code_ids_do_not_collide(db, tmp_path):
    db.add(_turn("1", 10, 1))
    db.flush()
    sync_agentos(db)
    root = tmp_path / "projects"
    write_log(root / "p" / "s.jsonl", [assistant("1")])  # same external_id text, other source
    import_claude_code(db, "1", root)
    assert db.query(AIUsage).count() == 2
    assert sync_agentos(db) == 0  # Claude Code ids don't confuse the AgentOS watermark
