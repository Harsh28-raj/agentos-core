"""Private, bounded extracted-text cache for local search (SPEC-P4.2)."""
from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.search.db import SchemaTooNew
from app.search.extract.cache import CacheOptions, ContentCache, cache_key
from app.search.extract.text import ExtractionLimits


def _key(data: bytes, kind: str = "text", revision: str = "1", limits: ExtractionLimits | None = None) -> str:
    return cache_key(data, kind, revision, limits or ExtractionLimits())


def test_key_covers_content_type_revision_and_limits():
    base = _key(b"hello")
    assert base == _key(b"hello")
    assert len({base, _key(b"other"), _key(b"hello", "pdf"), _key(b"hello", revision="2"),
                _key(b"hello", limits=ExtractionLimits(max_pdf_pages=2))}) == 5


def test_cache_persists_and_empty_text_is_a_hit(tmp_path):
    path = tmp_path / "cache" / "content.db"
    cache = ContentCache(path)
    assert cache.get(_key(b"one")) is None
    assert cache.put(_key(b"one"), "")
    assert ContentCache(path).get(_key(b"one")) == ""


def test_lru_and_entry_count_are_bounded(tmp_path):
    cache = ContentCache(tmp_path / "content.db", CacheOptions(max_entries=2, max_bytes=100))
    a, b, c = (_key(x) for x in (b"a", b"b", b"c"))
    assert cache.put(a, "a") and cache.put(b, "b")
    assert cache.get(a) == "a"
    assert cache.put(c, "c")
    assert cache.get(b) is None and cache.get(a) == "a" and cache.get(c) == "c"


def test_byte_limit_counts_utf8_and_oversize_does_not_evict(tmp_path):
    cache = ContentCache(tmp_path / "content.db", CacheOptions(max_entries=5, max_bytes=4))
    assert cache.put(_key(b"a"), "éé")
    assert not cache.put(_key(b"oversize"), "ééé")
    assert cache.get(_key(b"a")) == "éé"
    assert cache.put(_key(b"b"), "x")
    assert cache.get(_key(b"a")) is None and cache.get(_key(b"b")) == "x"


def test_concurrent_instances_do_not_lose_entries(tmp_path):
    path = tmp_path / "content.db"
    caches = [ContentCache(path) for _ in range(4)]

    def write(i: int) -> None:
        assert caches[i % 4].put(_key(str(i).encode()), str(i))

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(write, range(30)))
    assert all(caches[0].get(_key(str(i).encode())) == str(i) for i in range(30))


def test_concurrent_initialization_of_new_cache(tmp_path):
    path = tmp_path / "new-content.db"
    with ThreadPoolExecutor(max_workers=4) as pool:
        caches = list(pool.map(ContentCache, [path] * 4))
    assert caches[0].put(_key(b"a"), "a")
    assert caches[3].get(_key(b"a")) == "a"


def test_newer_schema_is_not_overwritten(tmp_path):
    path = tmp_path / "future.db"
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA user_version=999")
    with pytest.raises(SchemaTooNew):
        ContentCache(path)
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 999


def test_refuses_an_unrelated_database_without_modifying_it(tmp_path):
    path = tmp_path / "unrelated.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE important (value TEXT)")
        conn.execute("INSERT INTO important VALUES ('keep')")
    with pytest.raises(ValueError, match="not an empty content cache"):
        ContentCache(path)
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT value FROM important").fetchone() == ("keep",)
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "delete"


def test_cache_refuses_a_replaced_database(tmp_path):
    path = tmp_path / "content.db"
    cache = ContentCache(path)
    path.unlink()
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE important (value TEXT)")
        conn.execute("INSERT INTO important VALUES ('keep')")
    with pytest.raises(ValueError, match="not an empty content cache"):
        cache.put(_key(b"one"), "one")
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT value FROM important").fetchone() == ("keep",)
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "delete"


def test_deleted_cache_is_not_silently_recreated_by_a_stale_instance(tmp_path):
    path = tmp_path / "content.db"
    cache = ContentCache(path)
    path.unlink()
    with pytest.raises(sqlite3.OperationalError):
        cache.get(_key(b"one"))
    assert not path.exists()


def test_replacing_a_value_counts_only_its_new_size(tmp_path):
    cache = ContentCache(tmp_path / "content.db", CacheOptions(max_entries=2, max_bytes=4))
    key = _key(b"same")
    assert cache.put(key, "1234")
    assert cache.put(key, "12")
    assert cache.put(_key(b"other"), "34")
    assert cache.get(key) == "12" and cache.get(_key(b"other")) == "34"


@pytest.mark.parametrize("limits", [{"max_entries": 0}, {"max_bytes": 0}])
def test_invalid_cache_limits_are_rejected(limits):
    with pytest.raises(ValueError):
        CacheOptions(**limits)
