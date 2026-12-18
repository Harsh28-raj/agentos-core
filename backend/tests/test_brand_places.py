"""The rename inventory (D-31, P7.4): every file outside backend/app that holds the product name is listed with what a
rename does with it."""
import shutil

import pytest

from app.core import brand
from scripts import brand_places as places


def test_every_file_with_the_name_is_in_the_inventory():
    if shutil.which("git") is None:
        pytest.skip("git is needed to list tracked files")
    hits = places.scan(places.REPO, places.tracked_files(), brand.NAME)
    unknown = [h.path for h in hits if h.place is None]
    assert not unknown, "add these to scripts/brand_places.py PLACES, or read the name from a brand constant:\n" + \
        "\n".join(unknown)
    assert any(h.place and h.place.category == places.BRAND for h in hits)


def test_old_names_are_only_where_they_must_stay():
    """After a rename (SPEC-P7.4): the old name is left only in stored ids and the repository URL."""
    if shutil.which("git") is None:
        pytest.skip("git is needed to list tracked files")
    files = places.tracked_files()
    for name in brand.LEGACY_NAMES:
        hits = places.scan(places.REPO, files, name, places.LEGACY_PLACES)
        assert [h.path for h in hits if h.place is None] == []
    assert {p.category for p in places.LEGACY_PLACES} == {places.STORED, places.REPO_URL}


def test_an_unlisted_file_is_reported_and_skipped_paths_are_not(tmp_path):
    (tmp_path / "apps").mkdir()
    (tmp_path / "apps" / "new.ts").write_text("const title = 'Orbavel'", encoding="utf-8")
    (tmp_path / "NOTICE").write_text("Orbavel Core", encoding="utf-8")
    (tmp_path / "README.md").write_text("Orbavel", encoding="utf-8")
    (tmp_path / "blob.bin").write_bytes(b"\xff\xfeorbavel\x00\x81")
    hits = places.scan(tmp_path, ["apps/new.ts", "NOTICE", "README.md", "blob.bin", "missing.txt"], "orbavel")
    assert [(h.path, h.place is None) for h in hits] == [("apps/new.ts", True), ("NOTICE", False)]
    text = places.checklist(hits)
    assert "Set the new name:\n  NOTICE (1): product line" in text and "Not in the inventory" in text


def test_every_place_has_a_known_category():
    assert {p.category for p in (*places.PLACES, *places.LEGACY_PLACES)} <= set(places.CATEGORIES)
