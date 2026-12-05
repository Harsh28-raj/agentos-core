"""Benchmark for the filename index (SPEC-P4.1 "Performance budget"). Not part of the test suite.

    cd backend
    python scripts/bench_search_index.py                    # 1M synthetic rows + 50k-file real scan, temp dir
    python scripts/bench_search_index.py --rows 200000 --files 10000
    python scripts/bench_search_index.py --scan "C:\\Users\\me\\Documents"   # also scan a real folder (read only)

Reports: writer throughput (rows/s through the trigger-maintained FTS), search.db size, query latency p50/p95/p99 by
query kind over a mixed workload, on-disk scan throughput (files/s) and an unchanged incremental rescan.
"""
from __future__ import annotations

import argparse
import itertools
import os
import random
import re
import shutil
import statistics
import sys
import sysconfig
import tempfile
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.search import FileIndex, IndexEnvironment, IndexOptions, SearchFilters  # noqa: E402
from app.search.db import connect  # noqa: E402
from app.search.writer import UPSERT, BatchWriter  # noqa: E402

SYLLABLES = ("ka ri to na mo se lu vi da pe ro mi ta ne so fu ha ki re yo an el or in us ex al on "
             "port bud get rep ort plan data fin al sum mar y pho to scan doc ".split())
EXTS = ("pdf", "docx", "xlsx", "pptx", "txt", "md", "py", "js", "ts", "json", "png", "jpg", "mp4", "zip", "exe",
        "dll", "html", "css", "csv", "log")
SEPS = ("_", "-", " ", "", ".")
MAX_TREE_DEPTH = 8  # real trees are shallow; unbounded nesting inflated paths to ~1.5 KB/row


def _real_words(size: int) -> list[str]:
    """Identifier words from the Python standard library sources, most frequent first: an English/code-like trigram
    distribution, deterministic for a given Python version, no download."""
    counts: Counter[str] = Counter()
    for path in sorted(Path(sysconfig.get_paths()["stdlib"]).glob("*.py")):
        text = path.read_text(encoding="utf-8", errors="ignore")
        for token in re.findall(r"[A-Za-z]{3,}", text):
            for word in re.findall(r"[A-Z]?[a-z]{3,12}", token):
                counts[word.lower()] += 1
    return [w for w, _ in counts.most_common(size)]


def _vocab(rng: random.Random, size: int) -> list[str]:
    words: set[str] = set()
    while len(words) < size:
        words.add("".join(rng.choice(SYLLABLES) for _ in range(rng.randint(2, 4))))
    return sorted(words)


_ZIPF_WEIGHTS: dict[int, list[float]] = {}


def _zipf_pick(rng: random.Random, words: list[str]) -> str:
    """Rank r drawn with probability ~ 1/r (word frequencies in natural text)."""
    weights = _ZIPF_WEIGHTS.get(len(words))
    if weights is None:
        weights = _ZIPF_WEIGHTS[len(words)] = list(itertools.accumulate(1 / r for r in range(1, len(words) + 1)))
    return rng.choices(words, cum_weights=weights)[0]


def _name(rng: random.Random, words: list[str]) -> str:
    parts = [_zipf_pick(rng, words) for _ in range(rng.randint(1, 3))]
    if rng.random() < 0.4:
        parts.append(str(rng.randint(1, 2025)))
    return rng.choice(SEPS).join(parts)


def synthetic_rows(n: int, seed: int = 7, *, worst_case: bool = False):
    """A plausible drive: ~10 % directories, depth 1-9, Zipf-distributed words, so queries range from rare to broad."""
    rng = random.Random(seed)
    words = _vocab(rng, 4000) if worst_case else _real_words(20_000)
    root = "C:\\" if os.sep == "\\" else "/"
    dirs: list[tuple[str, int]] = [(root.rstrip(os.sep), 0)]
    rows = []
    now = time.time()
    while len(rows) < n:
        parent, depth = rng.choice(dirs[-300:]) if rng.random() < 0.8 else rng.choice(dirs)
        if (rng.random() < 0.1 or len(dirs) < 50) and depth < 9:
            name = _name(rng, words)
            path = parent + os.sep + name
            dirs.append((path, depth + 1))
            rows.append((1, parent or root, name, "", path, 0, int(now * 1e9), 1))
        else:
            ext = rng.choice(EXTS)
            name = f"{_name(rng, words)}.{ext}"
            rows.append((1, parent or root, name, ext, parent + os.sep + name, rng.randint(0, 10**8),
                         int((now - rng.random() * 3e8) * 1e9), 0))
    return rows, words


def _dedupe(rows):
    seen, out = set(), []
    for row in rows:
        if row[4] not in seen:
            seen.add(row[4])
            out.append(row)
    return out


def bench_writer(db_path: Path, rows) -> float:
    with FileIndex(db_path) as index:
        conn = connect(db_path)
        conn.execute("INSERT INTO roots (id, path, added_at) VALUES (1, ?, 0)", ("C:\\" if os.sep == "\\" else "/",))
        conn.close()
        del index
    writer = BatchWriter(lambda: connect(db_path), sep=os.sep)
    writer.start()
    start = time.perf_counter()
    for i in range(0, len(rows), 500):
        writer.put([(UPSERT, row) for row in rows[i:i + 500]])
    writer.close()
    return time.perf_counter() - start


def query_mix(rng: random.Random, names: list[str], words: list[str], exts: list[str], n: int):
    """`words` most common first; queries are sampled from real indexed names so most have at least one hit."""
    queries = []
    for _ in range(n):
        kind = rng.choices(("substring", "two words", "exact name", "short prefix", "ext filter", "rare word"),
                           weights=(40, 15, 10, 10, 15, 10))[0]
        name = rng.choice(names)
        if kind == "substring":
            stem = name.rsplit(".", 1)[0] or name
            size = rng.randint(3, min(12, max(3, len(stem))))
            start = rng.randint(0, max(0, len(stem) - size))
            queries.append((kind, stem[start:start + size], None))
        elif kind == "two words":
            queries.append((kind, f"{_zipf_pick(rng, words)} {rng.choice(words)[:5]}", None))
        elif kind == "exact name":
            queries.append((kind, name, None))
        elif kind == "short prefix":
            queries.append((kind, name[: rng.randint(1, 2)], None))
        elif kind == "ext filter":
            queries.append((kind, _zipf_pick(rng, words), rng.choice(exts)))
        else:
            queries.append((kind, rng.choice(words[len(words) // 2:]), None))
    return queries


def mix_from_index(db_path: Path, n: int):
    """A query mix from the names a real scan indexed: words by frequency, the 20 most common extensions."""
    conn = connect(db_path)
    names = [row[0] for row in conn.execute("SELECT name FROM files WHERE is_dir = 0")]
    exts = [row[0] for row in conn.execute(
        "SELECT ext FROM files WHERE ext != '' GROUP BY ext ORDER BY COUNT(*) DESC LIMIT 20")]
    conn.close()
    counts = Counter(w.lower() for name in names for w in re.split(r"[^0-9A-Za-z]+", name) if len(w) >= 3)
    words = [w for w, _ in counts.most_common()]
    return query_mix(random.Random(11), names, words, exts or ["txt"], n)


def _pct(values, p):
    values = sorted(values)
    return values[min(len(values) - 1, int(round(p / 100 * (len(values) - 1))))]


def bench_queries(db_path: Path, queries, label: str) -> None:
    """Twice: with the default 40 ms budget (what users get) and unbounded (the work each query really needs)."""
    for budget_label, budget in (("40 ms budget", 0.04), ("unbounded", 60.0)):
        with FileIndex(db_path, options=IndexOptions(query_budget_s=budget)) as index:
            for _, text, ext in queries[:50]:  # warm the page cache like a running app
                index.query(text, filters=SearchFilters(ext=ext))
            by_kind: dict[str, list[float]] = {}
            for kind, text, ext in queries:
                start = time.perf_counter()
                index.query(text, filters=SearchFilters(ext=ext))
                by_kind.setdefault(kind, []).append((time.perf_counter() - start) * 1000)
        every = [t for times in by_kind.values() for t in times]
        print(f"\nqueries {label}, {budget_label}: {len(every)} mixed  p50 {_pct(every, 50):.1f} ms  "
              f"p95 {_pct(every, 95):.1f} ms  p99 {_pct(every, 99):.1f} ms  max {max(every):.1f} ms  "
              f"over 40 ms: {sum(t > 40 for t in every) / len(every):.0%}")
        for kind, times in sorted(by_kind.items()):
            print(f"  {kind:<13} n={len(times):<4} p50 {statistics.median(times):6.1f} ms  "
                  f"p95 {_pct(times, 95):6.1f} ms")


def make_tree(root: Path, files: int, seed: int = 3) -> None:
    rng = random.Random(seed)
    words = _vocab(rng, 800)
    dirs = [root]
    for i in range(files):
        if i % 20 == 0:
            parent = rng.choice([d for d in dirs[-50:] if len(d.relative_to(root).parts) < MAX_TREE_DEPTH] or [root])
            d = parent / _name(rng, words)
            d.mkdir(parents=True, exist_ok=True)
            dirs.append(d)
        (rng.choice(dirs[-30:]) / f"{_name(rng, words)}-{i}.{rng.choice(EXTS)}").write_bytes(b"x")


def bench_scan(tmp: Path, folder: Path, label: str) -> Path:
    db_path = tmp / f"scan-{abs(hash(label))}.db"
    with FileIndex(db_path, environment=IndexEnvironment(clock=lambda: time.time() + 10)) as index:
        index.add_root(folder)
        first = index.scan()
        again = index.scan()
        stats = index.stats()
    size = sum(p.stat().st_size for p in tmp.glob(db_path.name + "*")) / 1e6
    rows = max(stats.files + stats.dirs, 1)
    print(f"\nscan {label}: {first.files_seen:,} entries in {first.elapsed:.1f} s = "
          f"{first.files_seen / max(first.elapsed, 1e-9):,.0f} entries/s, {first.errors} errors; "
          f"indexed {stats.files:,} files + {stats.dirs:,} dirs, {size:.0f} MB ({size * 1e6 / rows:.0f} B/row)")
    print(f"  unchanged rescan: {again.elapsed:.2f} s ({again.dirs_skipped:,} dirs skipped, "
          f"{again.dirs_scanned:,} re-listed, {again.upserted:,} rows written)")
    return db_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rows", type=int, default=1_000_000, help="synthetic rows (0: skip)")
    parser.add_argument("--worst-case", action="store_true",
                        help="build names from ~40 syllables (every trigram common) instead of real words")
    parser.add_argument("--queries", type=int, default=1000)
    parser.add_argument("--files", type=int, default=50_000, help="files in the on-disk synthetic tree (0: skip)")
    parser.add_argument("--scan", type=Path, help="also scan this real folder or drive (read only) and query it")
    args = parser.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="search_bench_"))
    try:
        if args.rows:
            rows, words = synthetic_rows(args.rows, worst_case=args.worst_case)
            rows = _dedupe(rows)
            db_path = tmp / "search.db"
            seconds = bench_writer(db_path, rows)
            size = sum(p.stat().st_size for p in tmp.glob("search.db*")) / 1e6
            kind = "worst case (names from ~40 syllables)" if args.worst_case else "stdlib-word names"
            print(f"synthetic, {kind}: "
                  f"paths mean {statistics.mean(len(r[4]) for r in rows):.0f} chars, "
                  f"names mean {statistics.mean(len(r[2]) for r in rows):.0f} chars")
            print(f"writer: {len(rows):,} rows in {seconds:.1f} s = {len(rows) / seconds:,.0f} rows/s; "
                  f"search.db {size:.0f} MB ({size * 1e6 / len(rows):.0f} B/row)")
            names = [r[2] for r in rows if not r[7]]
            bench_queries(db_path, query_mix(random.Random(11), names, words, list(EXTS), args.queries),
                          f"synthetic {len(rows):,} rows")
        if args.files:
            tree = tmp / "tree"
            make_tree(tree, args.files)
            bench_scan(tmp, tree, f"synthetic tree {args.files:,} files")
        if args.scan:
            db_path = bench_scan(tmp, args.scan, "real folder")
            bench_queries(db_path, mix_from_index(db_path, args.queries), "real folder")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
