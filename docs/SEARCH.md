# File search

FINAL_PLAN §6.3. Built so far: the filename index, live updates and scheduled rescans (`backend/app/search/`). These
are wired into the desktop app with content search (P4.2–P4.3), the `search` extension and the Search panel (P4.5).
Spec: [specs/SPEC-P4.1-filename-index.md](specs/SPEC-P4.1-filename-index.md).

## What it does
Indexes the **name and path** of every file and folder under the roots it is given (by default every fixed drive)
into its own SQLite file, `data/search.db` (SPEC-000). It finds files by any part of their name (substrings of 3+
characters via an FTS5 trigram index, 1–2 characters by name prefix) or by folder names on their path, in a few
milliseconds, and stays current with cheap incremental rescans. Never reads file contents. Never stores secrets
(`.env`, keys, credentials, password-manager exports) and never walks system/noise folders (deny-list below).

## Package layout (self-contained, D-33)
| File | Role |
|---|---|
| `index.py` | `FileIndex`: the one entry point (roots, scan, rebuild, query, stats, close) |
| `db.py` | connection + SPEC-000 pragmas, schema v1, migrations, trigram check |
| `scanner.py` | one root's iterative `os.scandir` walk, incremental diff, progress |
| `writer.py` | the single batched writer thread |
| `query.py` | tiered ranking, time budget, highlights/snippets |
| `denylist.py` | what is never stored or walked (`DEFAULT_DENYLIST`, `extended()`) |
| `drives.py` | `discover_roots()` (injectable OS listing) |

## API
```python
from app.search import FileIndex, SearchFilters, discover_roots

index = FileIndex(data_dir / "search.db")         # creates/migrates; raises SearchUnavailable without FTS5 trigram
for drive in discover_roots():                     # Windows: fixed drives (C:\, D:\); elsewhere: /
    index.add_root(drive)                          # ValueError if missing or overlapping a root
report = index.scan(progress=on_progress, cancel=stop_event)   # blocking: run in a thread
index.scan()                                       # incremental: only changed folders are re-listed
index.full_scan()                                  # re-list everything (in-place edits' size/mtime)
index.rebuild()                                    # wipe rows, full scan (after a deny-list change)
index.query("invoice 2024", limit=10, filters=SearchFilters(ext="pdf", modified_after=datetime(2024, 1, 1), root="D:\\"))
index.remove_root("D:\\"); index.stats(); index.close()       # close() runs PRAGMA optimize
```
`SearchResult`: `path`, `name`, `ext`, `size`, `modified` (epoch s), `is_dir`, `root_id`, `tier`, `score`,
`highlights` (spans of `path`), `snippet` (path shortened around the match, matches in `[ ]`). `Progress`:
`files_seen`, `dirs_scanned`, `dirs_skipped`, `errors`, `elapsed`, `rate`, `done`. A second scan, rebuild or root
removal while one runs raises `ScanBusy`.

## Ranking
Every word (split on spaces and `/` `\`) must appear, case-insensitively. Tiers, best first:
0 exact name · 1 name starts with the query · 2 name contains every word (FTS5 trigram) · 3 path contains every word
(through folders whose name matches). Within a tier: shorter name (0–1) or bm25 (2–3), then most recently modified.
Each tier is bounded (capped candidates, bm25 only on those) and tiers 1–3 share a 40 ms budget, after which the rows
already found are returned (newest first), so a very broad query on a huge index stays instant but may be partial.

## Storage (`search.db`)
`roots`, `files` (path, `parent_id`, name, ext, size, mtime_ns, is_dir, root), `dir_state` (folder mtime at its last
full listing), `files_fts` (FTS5 trigram on names, external content), `schema_version`. WAL, one writer thread, commits
every 5,000 rows or 1 s, so queries see results while the first scan runs.

## Incremental rescans
A folder's mtime changes when something is created, deleted or renamed directly in it. Unchanged folders (and not
"racy", i.e. modified ≥ 2 s before they were listed) are not re-listed; their subfolders are still visited. Vanished
entries are deleted (folders with their subtree). Edits that keep a folder's entries (a file's new size/mtime) are
picked up by `full_scan()`, and live by watchdog in P4.1b.

## Deny-list
Never stored: `.env`, `.env.*`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `credentials.json`, `token.json`, `.netrc`,
`.pgpass`, `.git-credentials`, SSH private keys, `*.kdbx`/`*.kdb`/`*.1pux`/`*.1pif`, `bitwarden_export*`,
`lastpass_export*`, `*password*.csv`, `logins.csv`, page/hibernation files. Never walked: `.git`, `node_modules`,
`__pycache__` and tool caches, `$Recycle.Bin`, `System Volume Information`, `.ssh`, `.gnupg`, `Windows\WinSxS` and
other servicing folders, `AppData\Local\Temp`, browser caches, `Library/Caches`, `/proc`, `/sys`, `/dev`, `/run`,
`/System/Volumes`. Symlinks and junctions are indexed but never followed. Add more with
`DEFAULT_DENYLIST.extended(dir_names=…, dir_paths=…, file_names=…, file_patterns=…)`.

## Numbers (`python scripts/bench_search_index.py`, Windows 11, Python 3.14, SQLite 3.50)
Windows 11, Python 3.14, SQLite 3.50, a laptop shared with other build sessions (timings are noisy). Script:
`backend/scripts/bench_search_index.py`.

| What | Result |
|---|---|
| Size, 1M synthetic rows (mean path 140 chars, name 17) | 484 MB = 488 B/row (was 1,156 B/row with path trigrams + `parent` text) |
| Writer throughput (FTS kept by triggers, 5,000-row commits) | 11,926 rows/s at 200k rows, 6,436 rows/s at 1M (random path order; a scan inserts in walk order) |
| Scan, on-disk tree of 50,000 files / 2,480 folders | 5,829 entries/s first scan; unchanged rescan 1.0 s, 2,481 folders skipped, 0 rows written |
| Scan, 10,000 files / 493 folders | 13,031 entries/s; unchanged rescan 74 ms |
| Query, small real folder (`backend/app`) | p95 2 ms |
| Query, 200k worst-case rows, before the budget | p50 19 ms, p95 111 ms (ext filter p95 222 ms: planner used the ext index → unary `+` fix) |
| Query, **1M worst-case rows** (names from ~40 syllables: every trigram is common), 40 ms budget | p50 42.5 ms, p95 55.4 ms, p99 59 ms, max 155 ms; rare words p95 9 ms, short prefixes p95 10 ms. Most broad queries hit the budget and return partial (newest-first) results; unbounded, tier 2 p95 is 0.4–1.8 s on this data |
| Query, **1M realistic rows** (names from Python stdlib identifiers, Zipf s=1; mean path 134 chars), 40 ms budget | p50 16.6 ms, **p95 44.9 ms**, p99 50.8 ms, max 61 ms; 19 % of queries reach the budget (partial). Unbounded: p50 20.6 ms, p95 200 ms |
| **Real drive** (E:\, a dev drive: 352,043 entries → 285,479 files + 57,973 folders indexed, 0 errors) | scan **11,790 entries/s** (29.9 s); 197 MB = 574 B/row; unchanged rescan 6.9 s (57,971 folders skipped, 0 writes) |
| Query, real drive, 40 ms budget | p50 7.0 ms, **p95 41.7 ms**, p99 46 ms; unbounded p95 41.9 ms (6 % of queries > 40 ms); substrings p95 15 ms |
| Query, 1M worst case, re-run with the final query code | p50 41.4 ms, p95 53.9 ms (57 % budget-bounded) |

Budget status: **p95 < 50 ms holds** on 1M realistic rows (44.9 ms) and on a real drive (41.7 ms). On the 1M
worst case (every trigram common) the budget bounds p95 at 54 ms and broad queries return the newest matches only.
Levers if real use shows more: trigram-frequency stats to query the rarest trigrams first, a smaller `query_cap`.

## Live updates (P4.1b, [spec](specs/SPEC-P4.1b-search-live-updates.md))
`IndexWatcher(index).start()` (in `app.search.watch`, imported only when used) runs one watchdog observer per root.
Events mark paths dirty; 0.5 s after the first one the dirty paths are reconciled with the disk (missing → delete with
its subtree, file → upsert, folder → upsert + walk) and written with `FileIndex.apply()`, the same writer and lock as
scans. Event→row ≈ 0.75 s (p50, Windows). Deny-listed entries are never written. A full buffer (10,000 paths), lost
events, a new folder over 20,000 entries or a dead observer → incremental rescan of that root. During a scan, changes
wait and are applied after it. `stop()` joins every thread; call `sync_roots()` after adding/removing a root.
`RescanJob` (`app.search.jobs`) is the scheduler job: incremental every 6 h, full when the marker file is ≥ 7 days old.

## Content extraction (P4.2, [spec](specs/SPEC-P4.2-content-extraction.md))

`app.search.extract` turns files in the folders the user chose into text chunks for content search (P4.3 ranks
them). The filename index above still never reads contents. One entry point:

```python
pool = ExtractionPool(PoolOptions())                     # on the running loop; await pool.close() on shutdown
extractor = ContentExtractor(FileAccess(chosen_folders, deny), ContentCache(cache_dir / "content.db"), pool)
doc = await extractor.extract_file(path)                 # -> ExtractedDocument(path, kind, chunks, cached)
```

| File | Role |
|---|---|
| `files.py` | `FileAccess.read`: real path (links resolved) must be inside a chosen folder; no deny-listed folder on the way or secret file name; regular file of a supported type; bounded read; the opened file must be the authorized one |
| `text.py`, `office.py` | bytes → text: UTF-8 text/code, PDF (`pypdf`), basic DOCX/PPTX/XLSX (standard library OOXML reader; archive, XML and output limits) |
| `worker.py` | `ExtractionPool`: long-lived spawned workers, one request each at a time; hard per-task timeout (kill + replace), crash recovery, bounded admission (`ExtractionBusy`) |
| `isolation.py` | Worker limits: Windows Job Object (768 MiB committed memory, below-normal priority, killed with the job) via `ctypes`; POSIX `RLIMIT_AS` + `nice` |
| `cache.py` | `ContentCache`: rebuildable SQLite under `cache/`, key = hash of bytes + kind + extractor revision (+ `pypdf` version) + limits; LRU by entry count and text bytes |
| `chunking.py` | `chunk_text`: source slices with Unicode offsets; paragraph → sentence → whitespace splits; char/token caps, overlap |
| `pipeline.py` | `ContentExtractor`: read → cache → worker → chunks; blocking work in threads, parsing in workers |

Errors carry user-safe messages only (`FileNotAllowed`, `ExtractionError`, `ExtractionBusy`). Workers disable
logging and warnings, so parser diagnostics, which can quote document text, never reach the app log.
Supported types: `kind_for()` in `files.py` (`.txt .md .csv .json .py .ts ...`, `.pdf .docx .pptx .xlsx`). Not
supported: legacy `.doc/.ppt/.xls`, scanned PDFs (no OCR), images, formatting, notes, headers. The `lxml`-based
Office libraries were not added for license reasons (REFERENCES.md §4).

## Content search (P4.3, [spec](specs/SPEC-P4.3-hybrid-content-search.md))

`app.search.rank` stores the extracted chunks in their own `content.db` and ranks them by words **and** meaning:

```python
index = ContentIndex(data_dir / "content.db")
await ContentIndexer(index, source_for, embedder, deny).run(chosen_folders)   # bounded: 500 files / 600 s per run
hits = await HybridSearch(index, embedder).search("budget for the offsite")    # -> [ContentHit(path, score, snippet, ...)]
```

| File | Role |
|---|---|
| `content_index.py` | `ContentIndex`: `documents`, `chunks`, FTS5 `chunks_fts` (`porter unicode61`, external content + triggers), `vectors` keyed by (text hash, model) so a chunk is embedded once; keyword (BM25) and semantic (cosine) queries; vector matrix cached in memory until the next write |
| `embedder.py` | `Embedder` protocol; `OllamaEmbedder` (`POST /api/embed`, batches of 32, nomic task prefixes); returns `None` when Ollama is down or the model is missing, never raises |
| `vectors.py` | float32 BLOB `pack`/`unpack`, `top_k_cosine` (numpy, normalized dot products) |
| `fusion.py`, `fts.py` | `reciprocal_rank_fusion` (k = 60) and `quote_fts` (each token quoted, OR-ed, max 16): ported from OpenJarvis (NOTICE) |
| `hybrid.py` | `HybridSearch.search`: BM25 top 200 + vector top 200 → RRF → best chunk per document; `matched_by` says which list found it; keyword-only when the query cannot be embedded |
| `indexer.py` | `ContentIndexer.run(folders)`: walk (deny-list, supported kinds), skip unchanged (size + mtime), extract, replace chunks, drop vanished files, embed missing chunks; `ContentIndexReport` |

App glue: `app/core/content_search.py` (`ContentSearch`: `content.db`, one extraction worker, Ollama from
`OLLAMA_BASE_URL` / `EMBEDDING_MODEL`, the `content-index` job every 30 min over `search_folders` in `config.toml`, and once right after Settings saves
new `search_folders`: `ContentSearch.index_soon()`, one run at a time).
Desktop + scheduler only. Measured: hybrid search over 20,000 chunks × 768-d vectors takes 152 ms (brute-force numpy;
`sqlite-vec` is not needed below ~100k chunks).

## In the app (P4.5, [spec](specs/SPEC-P4.5-search-extension-ui.md))
Desktop mode with background jobs on: `app/core/file_search.py` opens `search.db`, registers every fixed drive once,
starts the watcher, runs a first scan when the index is empty and registers the `search.rescan` job;
`app/core/content_search.py` keeps `content.db` (P4.3). `routers/search.py` serves both (API.md "Search") and opens
results (never programs or scripts, never deny-listed paths). The `search` built-in extension gives the agent
`search_files` / `search_content` over the same databases (read-only), and the desktop Search panel shows results as
you type.

## Eval (P4.6, [spec](specs/SPEC-P4.6-search-eval.md))
`backend/evals/search/`: 47 queries over a generated 705-file tree (look-alike distractors), real filename index +
content pipeline. Keyword-only: files hit@5 97 %, content 100 %, overall 98 % (target 80 %). Meaning cases need
Ollama (`--ollama`). Run: `cd backend && python -m evals.search.run --out evals/results/search.md`.
