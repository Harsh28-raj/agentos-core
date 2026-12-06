"""Search eval (SPEC-P4.6): the case file is valid, scoring is right, and the filename index meets its target."""
from __future__ import annotations

import random
from pathlib import Path

from evals.search import corpus
from evals.search.run import TARGET_TOP5, Outcome, load_cases, rank_of, render_markdown, run_eval, summarize


def test_cases_are_valid_and_point_at_corpus_files():
    cases = load_cases()
    assert 30 <= len([c for c in cases if not c.meaning]) <= 50
    assert len({c.id for c in cases}) == len(cases)
    targets = set(corpus.NAMED_FILES) | set(corpus.CONTENT_FILES)
    for case in cases:
        assert case.mode in {"files", "content"} and case.query.strip()
        assert case.expect in targets, case.id
        assert case.mode == "content" or case.expect in corpus.NAMED_FILES, case.id


def test_corpus_is_deterministic_and_never_duplicates_a_target(tmp_path):
    first = corpus.distractor_paths(random.Random(corpus.SEED))
    assert first == corpus.distractor_paths(random.Random(corpus.SEED))
    stems = {Path(p).stem.lower() for p in [*corpus.NAMED_FILES, *corpus.CONTENT_FILES]}
    assert not any(Path(p).stem.lower() in stems for p in first)
    counts = corpus.build(tmp_path / "c")
    assert counts["files"] == sum(1 for p in (tmp_path / "c").rglob("*") if p.is_file())


def test_rank_and_summary(tmp_path):
    root = tmp_path
    paths = [str(root / "a" / "x.txt"), str(root / "b" / "y.txt")]
    assert rank_of("b/y.txt", paths, root) == 2 and rank_of("c.txt", paths, root) is None
    outcomes = [Outcome("1", "files", "q", 1, True, ()), Outcome("2", "files", "q", 6, True, ()),
                Outcome("3", "content", "q", None, True, ()), Outcome("4", "meaning", "q", None, False, ())]
    report = summarize(outcomes)
    assert report["overall"] == {"cases": 3, "hit@1": 0.333, "hit@5": 0.333, "mrr": round((1 + 1 / 6) / 3, 3)}
    assert report["skipped"] == ["4"] and report["passed"] is False


def test_filename_search_meets_the_target():
    report = run_eval(load_cases(), modes=("files",))
    assert report["by_mode"]["files"]["cases"] >= 30
    assert report["overall"]["hit@5"] >= TARGET_TOP5, render_markdown(report)
