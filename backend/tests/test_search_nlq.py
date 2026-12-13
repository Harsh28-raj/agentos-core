"""Plain-language file search (SPEC-P4.4): rules, the model's checked answer, the cache, the filters-only listing and
the API."""
from __future__ import annotations

import os
import time
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core import config, desktop
from app.core.search_understanding import SearchUnderstanding
from app.routers import search as search_router
from app.search import FileIndex, IndexEnvironment, IndexOptions, SearchFilters
from app.search.nlq import TYPE_GROUPS, SearchIntent, from_model, intent_dict, model_prompt, parse_rules

TODAY = date(2026, 4, 15)  # a Wednesday
LOCAL = "http://127.0.0.1:10000"
AUTH = {"Authorization": "Bearer tok"}


def rules(text: str, today: date = TODAY) -> SearchIntent:
    return parse_rules(text, today)


# --- rules ----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("text", "group"), [
    ("pdfs", "pdf"), ("PDF", "pdf"), ("word docs", "word"), ("excel", "spreadsheet"), ("spreadsheets", "spreadsheet"),
    ("slides", "presentation"), ("powerpoint", "presentation"), ("photos", "image"), ("screenshots", "image"),
    ("videos", "video"), ("music", "audio"), ("zip", "archive"), ("text files", "text"), ("code files", "code"),
    ("scripts", "code"),
])
def test_type_words(text, group):
    intent = rules(text)
    assert intent.types == (group,) and intent.query == "" and intent.source == "rules"


def test_bare_and_dotted_extensions_but_not_a_dot_inside_a_name():
    assert rules("budget docx").exts == ("docx",) and rules("budget docx").query == "budget"
    assert rules("main .py").exts == ("py",)
    assert rules("go home").source == "plain"  # "go" needs a dot
    report = rules("report.pdf")
    assert report.source == "plain" and report.query == "report.pdf"


def test_an_extension_inside_a_named_type_is_not_repeated():
    intent = rules("pdf .pdf")
    assert intent.types == ("pdf",) and intent.exts == ()
    assert intent.all_exts() == ("pdf",)


def test_several_types_join_their_extensions():
    intent = rules("pdf or word docs")
    assert intent.types == ("pdf", "word")
    assert set(intent.all_exts()) == {"pdf", *TYPE_GROUPS["word"]}


@pytest.mark.parametrize(("text", "after", "before", "label"), [
    ("today", date(2026, 4, 15), date(2026, 4, 16), "today"),
    ("yesterday", date(2026, 4, 14), date(2026, 4, 15), "yesterday"),
    ("this week", date(2026, 4, 13), date(2026, 4, 16), "this week"),  # weeks start Monday
    ("last week", date(2026, 4, 6), date(2026, 4, 13), "last week"),
    ("this month", date(2026, 4, 1), date(2026, 4, 16), "this month"),
    ("last month", date(2026, 3, 1), date(2026, 4, 1), "last month"),
    ("this year", date(2026, 1, 1), date(2026, 4, 16), "this year"),
    ("last year", date(2025, 1, 1), date(2026, 1, 1), "last year"),
    ("last 3 days", date(2026, 4, 13), date(2026, 4, 16), "last 3 days"),
    ("past 2 weeks", date(2026, 4, 1), date(2026, 4, 16), "last 2 weeks"),
    ("last 1 month", date(2026, 3, 15), date(2026, 4, 16), "last 1 month"),
    ("march", date(2026, 3, 1), date(2026, 4, 1), "March 2026"),
    ("april", date(2026, 4, 1), date(2026, 5, 1), "April 2026"),  # this month included
    ("december", date(2025, 12, 1), date(2026, 1, 1), "December 2025"),  # not reached yet: last year's
    ("from may", date(2025, 5, 1), date(2025, 6, 1), "May 2025"),
    ("in march 2024", date(2024, 3, 1), date(2024, 4, 1), "March 2024"),
    ("from 2024", date(2024, 1, 1), date(2025, 1, 1), "2024"),
    ("since 2025", date(2025, 1, 1), None, "since 2025"),
    ("since march", date(2026, 3, 1), None, "since 1 Mar 2026"),
])
def test_time_phrases(text, after, before, label):
    intent = rules(text)
    assert (intent.after, intent.before, intent.time_label) == (after, before, label)
    assert intent.query == ""


def test_month_wrap_and_year_bounds():
    jan = date(2026, 1, 20)
    assert (rules("last month", jan).after, rules("last month", jan).before) == (date(2025, 12, 1), date(2026, 1, 1))
    assert rules("march", date(2026, 2, 10)).after == date(2025, 3, 1)
    assert rules("from 2027").source == "plain"  # the future is not a year filter
    assert rules("from 1999").source == "plain"
    assert rules("budget 2026").source == "plain"  # a year without a preposition is a name word
    assert rules("may i see notes").source == "plain"  # "may" alone is a verb


def test_counts_are_clamped():
    assert rules("last 0 days").after == TODAY
    assert rules("last 999 months").after == date(2016, 4, 15)


def test_fillers_drop_only_when_something_was_understood():
    intent = rules("find my invoice pdf from last month")
    assert (intent.query, intent.types, intent.time_label) == ("invoice", ("pdf",), "last month")
    assert rules("find my invoice").query == "find my invoice"  # nothing understood: untouched
    assert rules("  the   board  notes ").query == "the board notes"


def test_only_the_first_time_phrase_counts():
    intent = rules("notes yesterday today")
    assert intent.time_label == "yesterday" and intent.query == "notes today"


# --- the model's answer -------------------------------------------------------------------------------------------

TEXT = "the slides I made for the board in March"


def test_a_valid_model_reply_is_accepted():
    intent = from_model({"query": "board", "types": ["presentation"], "after": "2026-03-01", "before": "2026-04-01"},
                        TEXT, TODAY)
    assert intent == SearchIntent(query="board", types=("presentation",), after=date(2026, 3, 1),
                                  before=date(2026, 4, 1), time_label="1 Mar 2026 – 31 Mar 2026", source="model")
    assert from_model({"query": "", "types": [], "after": None, "before": None}, TEXT, TODAY).has_filters is False


@pytest.mark.parametrize("reply", [
    "not a dict",
    {"query": "board", "types": ["slideshow"]},  # unknown type
    {"query": "board", "types": "presentation"},  # not a list
    {"query": "board", "after": "March"},  # not ISO
    {"query": "board", "after": 20260301},  # not a string
    {"query": "board", "after": "2026-05-01"},  # future
    {"query": "board", "before": "2026-04-20"},  # future
    {"query": "board", "after": "2026-04-01", "before": "2026-03-01"},  # after >= before
    {"query": "invoice board", "types": []},  # an invented word
    {"query": 5},
])
def test_invalid_model_replies_are_rejected(reply):
    assert from_model(reply, TEXT, TODAY) is None


def test_the_prompt_names_the_groups_and_today():
    prompt = model_prompt(TODAY)
    assert "2026-04-15 (Wednesday)" in prompt and all(group in prompt for group in TYPE_GROUPS)


def test_intent_dict_has_the_chips():
    body = intent_dict(rules("invoice pdf .py from last month"))
    assert body == {"query": "invoice", "types": ["pdf"], "exts": ["pdf", "py"], "after": "2026-03-01",
                    "before": "2026-04-01", "labels": ["PDF", ".py", "last month"], "source": "rules"}


# --- SearchUnderstanding ------------------------------------------------------------------------------------------

class FakeAsk:
    def __init__(self, reply=None, error: Exception | None = None):
        self.reply, self.error, self.calls = reply, error, []

    def __call__(self, system: str, user: str):
        self.calls.append(user)
        if self.error:
            raise self.error
        return self.reply


GOOD = {"query": "board", "types": ["presentation"], "after": "2026-03-01", "before": "2026-04-01"}


def test_rules_without_the_model_unless_asked():
    ask = FakeAsk(GOOD)
    understanding = SearchUnderstanding(ask, today=lambda: TODAY)
    assert understanding.model_available
    assert understanding.understand("pdfs last week").source == "rules"
    assert ask.calls == []
    assert SearchUnderstanding(None, today=lambda: TODAY).understand(TEXT, use_model=True).source == "rules"


def test_the_model_is_used_on_request_and_cached():
    ask = FakeAsk(GOOD)
    understanding = SearchUnderstanding(ask, today=lambda: TODAY)
    assert understanding.understand(TEXT, use_model=True).source == "model"
    assert understanding.understand("  The slides I made for the board in march ", use_model=True).source == "model"
    assert len(ask.calls) == 1


@pytest.mark.parametrize("ask", [FakeAsk({"query": "invoice"}), FakeAsk(error=RuntimeError("down"))])
def test_a_bad_or_failed_model_call_keeps_the_rules(ask, caplog):
    understanding = SearchUnderstanding(ask, today=lambda: TODAY)
    intent = understanding.understand(TEXT, use_model=True)
    assert intent.source == "rules" and intent.types == ("presentation",)
    assert TEXT not in caplog.text  # queries are not logged


# --- query: before and the filters-only listing -------------------------------------------------------------------

DAY = 86_400.0


@pytest.fixture
def dated(tmp_path):
    root = tmp_path / "tree"
    root.mkdir()
    now = time.time()
    files = {"invoice-old.pdf": now - 40 * DAY, "invoice-new.pdf": now - 5 * DAY, "notes.pdf": now - 2 * DAY,
             "invoice.txt": now - 3 * DAY, "photo.png": now - 1 * DAY}
    for name, mtime in files.items():
        path = root / name
        path.write_bytes(b"x")
        os.utime(path, (mtime, mtime))
    with FileIndex(tmp_path / "search.db", environment=IndexEnvironment(clock=lambda: time.time() + 10),
                   options=IndexOptions(flush_seconds=0.05)) as index:
        index.add_root(str(root))
        index.scan()
        yield index, now


def _names(index, text, **filters):
    return [Path(r.path).name for r in index.query(text, limit=20, filters=SearchFilters(**filters))]


def test_modified_before_is_exclusive_and_combines_with_after(dated):
    index, now = dated
    assert _names(index, "invoice", ext="pdf", modified_before=now - 10 * DAY) == ["invoice-old.pdf"]
    assert _names(index, "invoice", ext="pdf", modified_after=now - 10 * DAY, modified_before=now) == [
        "invoice-new.pdf"]


def test_filters_only_lists_the_newest_first(dated):
    index, now = dated
    assert _names(index, "", ext="pdf") == ["notes.pdf", "invoice-new.pdf", "invoice-old.pdf"]
    assert _names(index, "", ext=["pdf", "png"], modified_after=now - 3 * DAY) == ["photo.png", "notes.pdf"]
    assert _names(index, "") == []  # no words and no filters: nothing


def test_filters_only_listing_never_sorts_the_whole_index(tmp_path):
    """On a 1.6M-file index a full sort ran out of its time budget and listed nothing: it must walk an index newest
    first instead (no temporary sort), with and without a file type."""
    import re

    from app.search import db as search_db
    from app.search import query as search_query

    conn = search_db.connect(tmp_path / "s.db")
    search_db.migrate(conn)
    plans = []
    real_rows = search_query._Budget.rows

    def rows(self, sql, params):
        plans.append(" ".join(r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params)))
        return real_rows(self, sql, params)

    search_query._Budget.rows = rows
    try:
        search_query.search(conn, "", search_query.QueryOptions(ext=["pdf", "py"], modified_after=1.0))
        search_query.search(conn, "", search_query.QueryOptions(modified_after=1.0, modified_before=2.0))
    finally:
        search_query._Budget.rows = real_rows
        conn.close()
    assert len(plans) == 3
    assert all("TEMP B-TREE" not in plan for plan in plans), plans
    assert sum(bool(re.search(r"ix_files_ext_mtime", p)) for p in plans) == 2
    assert "ix_files_mtime" in plans[2]


# --- API ----------------------------------------------------------------------------------------------------------

@pytest.fixture
def api(client, monkeypatch):
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(desktop, "_local_token", "tok")
    yield TestClient(client.app, base_url=LOCAL)
    client.app.dependency_overrides.pop(search_router.get_understanding, None)
    client.app.state.file_search = None


def _understanding(client, ask):
    understanding = SearchUnderstanding(ask, today=lambda: TODAY)
    client.app.dependency_overrides[search_router.get_understanding] = lambda: understanding


def test_understand_uses_rules_and_the_model_only_when_asked(api, client):
    ask = FakeAsk(GOOD)
    _understanding(client, ask)
    body = api.get("/api/v1/search/understand", params={"q": "invoice pdf from last month"}, headers=AUTH).json()
    assert body["query"] == "invoice" and body["labels"] == ["PDF", "last month"]
    assert body["source"] == "rules" and body["model_available"] is True and ask.calls == []
    body = api.get("/api/v1/search/understand", params={"q": TEXT, "model": "true"}, headers=AUTH).json()
    assert body["source"] == "model" and body["types"] == ["presentation"] and len(ask.calls) == 1


def test_understand_without_a_key_says_so(api, client):
    _understanding(client, None)
    body = api.get("/api/v1/search/understand", params={"q": TEXT, "model": "true"}, headers=AUTH).json()
    assert body["source"] == "rules" and body["model_available"] is False
    assert api.get("/api/v1/search/understand", params={"q": "x"}).status_code == 401


class FakeFileSearch:
    def __init__(self):
        self.calls = []

    async def search(self, query, limit=50, filters=None):
        self.calls.append((query, limit, filters))
        return []


def test_files_takes_exts_and_dates_and_may_have_no_words(api, client):
    fake = client.app.state.file_search = FakeFileSearch()
    url = "/api/v1/search/files"
    assert api.get(url, params={"q": "", "exts": "pdf,.DOCX", "after": 100, "before": 200},
                   headers=AUTH).status_code == 200
    query, _, filters = fake.calls[-1]
    assert query == "" and filters == SearchFilters(ext=["docx", "pdf"], modified_after=100, modified_before=200)
    assert api.get(url, params={"q": "x", "ext": "pdf"}, headers=AUTH).status_code == 200
    assert fake.calls[-1][2].ext == ["pdf"]
    assert api.get(url, params={"q": " "}, headers=AUTH).status_code == 422
    assert api.get(url, params={"q": "x", "exts": "p/f"}, headers=AUTH).status_code == 422
    too_many = ",".join(f"e{i}" for i in range(21))
    assert api.get(url, params={"q": "x", "exts": too_many}, headers=AUTH).status_code == 422
