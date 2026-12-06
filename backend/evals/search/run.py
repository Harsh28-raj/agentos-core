"""Search eval (SPEC-P4.6): the real filename index and content search over a generated tree, scored by rank.

    cd backend && python -m evals.search.run [--ollama] [--json] [--out evals/results/search.md]

Builds `corpus.py`'s tree in a temp folder, indexes it with `FileIndex` and the real content pipeline (extraction
workers → `ContentIndexer` → `HybridSearch`), runs `cases.json` and reports hit@1, hit@5 and MRR per mode. Meaning
cases are scored only when an embedder answers (`--ollama` and Ollama running); otherwise they are listed as skipped.
Target (FINAL_PLAN §11): the right file in the top 5 for ≥ 80 % of the scored cases.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from app.search import FileIndex, SearchFilters
from app.search.denylist import DEFAULT_DENYLIST, DenyList
from app.search.extract.cache import ContentCache
from app.search.extract.files import FileAccess
from app.search.extract.pipeline import ContentExtractor
from app.search.extract.worker import ExtractionPool, PoolOptions
from app.search.index import IndexEnvironment
from app.search.rank import ContentIndex, ContentIndexer, HybridSearch, OllamaConfig, OllamaEmbedder
from app.search.rank.indexer import IndexerOptions
from evals.search import corpus

CASES = Path(__file__).with_name("cases.json")
TOP_K = 5
TARGET_TOP5 = 0.80
# The generated tree lives under the OS temp folder, which the default deny-list skips as noise; secret-file rules
# stay on.
EVAL_DENYLIST: DenyList = replace(DEFAULT_DENYLIST, dir_paths=())


@dataclass(frozen=True, slots=True)
class Case:
    id: str
    mode: str          # files | content
    query: str
    expect: str        # path relative to the corpus root, "/" separated
    ext: str | None = None
    meaning: bool = False


@dataclass(frozen=True, slots=True)
class Outcome:
    id: str
    mode: str
    query: str
    rank: int | None   # 1-based rank of the expected file, None if not in the results
    scored: bool
    top: tuple[str, ...]


def load_cases(path: Path = CASES) -> list[Case]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [Case(**case) for case in data["cases"]]


def rank_of(expected: str, paths: Sequence[str], root: Path) -> int | None:
    want = os.path.normcase(os.path.normpath(root / expected))
    for i, path in enumerate(paths, 1):
        if os.path.normcase(os.path.normpath(path)) == want:
            return i
    return None


def summarize(outcomes: Sequence[Outcome]) -> dict[str, Any]:
    def stats(items: Sequence[Outcome]) -> dict[str, Any]:
        n = len(items)
        hit = lambda k: sum(1 for o in items if o.rank is not None and o.rank <= k)  # noqa: E731
        mrr = sum(1 / o.rank for o in items if o.rank) / n if n else 0.0
        return {"cases": n, "hit@1": round(hit(1) / n, 3) if n else 0.0, "hit@5": round(hit(TOP_K) / n, 3) if n else 0.0,
                "mrr": round(mrr, 3)}

    scored = [o for o in outcomes if o.scored]
    by_mode = {mode: stats([o for o in scored if o.mode == mode]) for mode in ("files", "content", "meaning")}
    overall = stats(scored)
    return {"overall": overall, "by_mode": by_mode, "skipped": [o.id for o in outcomes if not o.scored],
            "passed": overall["hit@5"] >= TARGET_TOP5, "target_hit@5": TARGET_TOP5}


async def _index_content(root: Path, work: Path, embedder: OllamaEmbedder | None) -> tuple[ContentIndex, float]:
    index = ContentIndex(work / "content.db")
    cache = ContentCache(work / "cache" / "text.db")
    pool = ExtractionPool(PoolOptions(max_workers=2, max_pending=4))
    started = time.perf_counter()
    try:
        indexer = ContentIndexer(index, lambda folders: ContentExtractor(FileAccess(folders, EVAL_DENYLIST), cache, pool),
                                 embedder, EVAL_DENYLIST, IndexerOptions(max_files=5_000, max_seconds=1_800))
        await indexer.run([str(root)])
    finally:
        await pool.close()
    return index, time.perf_counter() - started


def _embedder(use_ollama: bool) -> OllamaEmbedder | None:
    if not use_ollama:
        return None
    embedder = OllamaEmbedder(OllamaConfig(os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
                                           os.environ.get("EMBEDDING_MODEL", "nomic-embed-text")))
    return embedder if embedder.embed_query("ping") is not None else None


def run_eval(cases: Sequence[Case], *, use_ollama: bool = False,
             modes: Sequence[str] = ("files", "content")) -> dict[str, Any]:
    """`modes`: which indexes to build; cases of the other mode are left out (the CI test runs "files" only)."""
    cases = [c for c in cases if c.mode in modes]
    with tempfile.TemporaryDirectory(prefix="search-eval-") as tmp:
        work = Path(tmp)
        root = work / "corpus"
        counts = corpus.build(root)
        embedder = _embedder(use_ollama)

        files = FileIndex(work / "search.db", environment=IndexEnvironment(deny=EVAL_DENYLIST))
        files.add_root(root)
        started = time.perf_counter()
        files.scan()
        scan_s = time.perf_counter() - started
        content, index_s = asyncio.run(_index_content(root, work, embedder)) if "content" in modes else (None, 0.0)
        hybrid = HybridSearch(content, embedder) if content else None

        outcomes = []
        for case in cases:
            if case.mode == "files":
                paths = [r.path for r in files.query(case.query, limit=TOP_K * 2,
                                                     filters=SearchFilters(ext=case.ext) if case.ext else None)]
            else:
                assert hybrid is not None
                paths = [h.path for h in hybrid.search(case.query, limit=TOP_K * 2)]
            scored = not case.meaning or embedder is not None
            mode = "meaning" if case.meaning else case.mode
            outcomes.append(Outcome(case.id, mode, case.query, rank_of(case.expect, paths, root), scored,
                                    tuple(Path(p).name for p in paths[:TOP_K])))
        files.close()
    report = summarize(outcomes)
    report.update(corpus=counts, embeddings=embedder is not None, timings_s={"file_scan": round(scan_s, 2),
                  "content_index": round(index_s, 2)}, outcomes=[asdict(o) for o in outcomes])
    return report


def render_markdown(report: dict[str, Any]) -> str:
    o, m = report["overall"], report["by_mode"]
    lines = ["# Search eval (SPEC-P4.6)", "",
             f"Corpus: {report['corpus']['files']} generated files ({report['corpus']['content_files']} text "
             f"documents). Embeddings: {'on' if report['embeddings'] else 'off (keyword-only; meaning cases skipped)'}.",
             f"Target: right file in the top {TOP_K} for >= {TARGET_TOP5:.0%} of scored cases -> "
             f"**{'met' if report['passed'] else 'NOT met'}**.", "",
             "| Mode | Cases | hit@1 | hit@5 | MRR |", "|---|---|---|---|---|"]
    for name, s in [*m.items(), ("overall", o)]:
        if s["cases"]:
            lines.append(f"| {name} | {s['cases']} | {s['hit@1']:.0%} | {s['hit@5']:.0%} | {s['mrr']:.2f} |")
    misses = [x for x in report["outcomes"] if x["scored"] and (x["rank"] is None or x["rank"] > TOP_K)]
    lines += ["", f"Index time: file scan {report['timings_s']['file_scan']} s, content "
              f"{report['timings_s']['content_index']} s.", "", "## Misses (not in the top 5)", ""]
    lines += [f"- `{x['id']}` \"{x['query']}\" -> top: {', '.join(x['top']) or 'nothing'}" for x in misses] or ["None."]
    if report["skipped"]:
        lines += ["", f"Skipped (need embeddings): {', '.join(report['skipped'])}."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ollama", action="store_true", help="use Ollama embeddings when it is running")
    parser.add_argument("--json", action="store_true", help="print the full report as JSON")
    parser.add_argument("--out", type=Path, help="also write the Markdown report here")
    args = parser.parse_args(argv)
    report = run_eval(load_cases(), use_ollama=args.ollama)
    text = render_markdown(report)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(json.dumps(report, indent=2) if args.json else text)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
