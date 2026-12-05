# SPEC-P4.1: Filename + path index core (all drives)

**Step:** P4.1 · **Status:** done · **FINAL_PLAN:** §6.3 items 1 and 4, §3 rule 6 · **Decisions:** D-33 · **Arch:**
SPEC-000 (storage layout `data/search.db`, SQLite settings, concurrency)

## Goal
A self-contained package that indexes the name and path of every file on the user's drives into its own SQLite file,
keeps it current with cheap incremental rescans, and answers "find the file called something like X" in well under
50 ms, so P4.5 can offer instant search as you type.

## Non-goals
Live updates (`watchdog`) and the scheduled rescan job: P4.1b. File contents, embeddings, hybrid ranking: P4.2/P4.3.
Plain-language filters: P4.4. Wiring into the app, extension, UI, HTTP/MCP: P4.5 (the package is not imported by the
app yet). NTFS MFT/USN reader: later (needs admin). No new dependencies.

## User flows (end to end, as the host will drive them in P4.1b/P4.5)
1. First run → host calls `discover_roots()` → `add_root()` per fixed drive → `scan(progress=…)` in a worker thread →
   rows commit every second, so `query()` already returns results while the first scan runs → `Root.last_scan_at`
   set when a root finishes. Failure paths: a root that is missing or unreadable is counted in `errors` and keeps its
   rows; unreadable folders are counted and skipped; the user cancels → `cancel.set()` → scan stops after the current
   folder, `cancelled=True`, `last_scan_at` unchanged, the next scan continues where it is needed.
2. Later rescans (P4.1b schedule) → `scan()` re-lists only folders whose mtime changed → adds, renames and deletes
   applied. `full_scan()` re-lists everything (picks up in-place edits' size/mtime); `rebuild()` wipes and rescans.
3. User types → host debounces → `query(text, limit, filters)` → ranked `SearchResult`s with
   highlight spans and a snippet. A second scan while one runs → `ScanBusy`.

## CRUD matrix
| Entity | Create | Read | Update | Delete | Who / scope |
|---|---|---|---|---|---|
| Root | `add_root(path)` (ValueError: not a directory, overlaps a root; idempotent for the same path) | `roots()` | `scan()` sets `last_scan_*` | `remove_root(id or path)` (cascades to its rows; ValueError unknown; ScanBusy during a scan) | the one local user (desktop); the host decides which roots |
| Indexed entry (file/folder) | `scan()` | `query()`, `stats()` | `scan()` (size/mtime on re-list; `full_scan()` for in-place edits) | `scan()` (vanished), `rebuild()`, `remove_root()` | — |
| Index as a whole | first `FileIndex(path)` (migrates) | — | `rebuild()` | host deletes `search.db*` (`wipe`, P7.2) | — |

## Contract (Python API, `app.search`)
- `FileIndex(db_path, *, environment=IndexEnvironment(), options=IndexOptions())`; the environment carries the
  injected deny-list, clock and scandir;
  `IndexOptions(batch_rows=5000, flush_seconds=1.0, max_workers=8, query_cap=500, query_budget_s=0.04)`; `close()` runs
  `PRAGMA optimize`. Raises `SearchUnavailable` (no FTS5 trigram: SQLite < 3.34), `SchemaTooNew`.
- `add_root(path) -> Root` · `roots() -> list[Root]` · `remove_root(root: int | str) -> None`.
- `scan(roots=None, *, progress=None, cancel=None, progress_interval=0.5) -> ScanReport` (blocking; the
  host runs it in a thread). `full_scan()` accepts the same arguments and re-lists everything;
  `rebuild(*, progress, cancel, progress_interval) -> ScanReport`.
- `Progress(files_seen, dirs_scanned, dirs_skipped, errors, elapsed, rate, done)`, called from a scan thread at most
  every `progress_interval` s and once at the end. `ScanReport(roots: tuple[RootScan], files_seen, dirs_scanned,
  dirs_skipped, errors, upserted, deleted, elapsed, cancelled)`.
- `query(text, limit=10, filters=SearchFilters()) -> list[SearchResult]`; `ext` "pdf" / ".PDF" /
  list; `modified_after` datetime or epoch s; `root` id or path (ValueError if unknown); `limit < 1` → ValueError.
  `SearchResult(path, name, ext, size, modified, is_dir, root_id, tier, score, highlights, snippet)`.
- `stats() -> IndexStats(files, dirs, roots)` · `discover_roots(list_drives=None) -> list[str]` · `DenyList`,
  `DEFAULT_DENYLIST`, `DenyList.extended(...)`.

## Data model (`search.db`, owned by this package, schema v1)
- `schema_version(version)`; `migrate(conn, migrations, target)` applies numbered migrations in one transaction and
  refuses a newer file.
- `roots(id, path UNIQUE, added_at, last_scan_at, last_scan_seconds, last_scan_errors)`.
- `files(id, root_id → roots ON DELETE CASCADE, parent_id, name COLLATE NOCASE, ext, path UNIQUE, size, mtime_ns,
  is_dir)`; indexes `(parent_id)` (rescan diff), `(name, ext, mtime_ns)` (exact/prefix lookups with ext/mtime filters
  evaluated in the index), plus the `path` UNIQUE index (upserts, subtree deletes, "path contains" subtrees).
  `parent_id` is NULL for a root's direct children (a root is not a row).
- `dir_state(path PK, root_id, mtime_ns, scanned_at) WITHOUT ROWID`: a folder's mtime when it was last fully listed.
- `files_fts`: FTS5, `tokenize='trigram'`, `detail=full`, **external content** (`content='files'`) on `name` only,
  kept in sync by insert/delete/update triggers.

Why external content: the text is stored once (in `files`), the FTS table only holds the index, `bm25()` works, and
deletes stay correct through the triggers (contentless tables need `contentless_delete`, SQLite 3.43+, and cannot
return the indexed text). Why names only (a deviation from "name and path" in the step brief, measured): every file
repeats its folders' path, so path trigrams cost +375 B/row (1,105 → 730 B/row before the `parent_id` change),
cut write speed and made broad queries scan huge posting lists; "path contains" is answered through folders whose
name matches instead (below). Measured on 200k synthetic rows (mean path 134 chars): 1,156 → 501 B/row,
3,347 → 11,926 rows/s.

## Design
- `db.py` store and schema; `writer.py` the single writer; `scanner.py` one root's walk; `query.py` ranking;
  `denylist.py`, `drives.py`; `index.py` the facade. Injected: db path, deny-list, clock, `scandir`, drive listing.
- **Scanner:** iterative `os.scandir` (explicit stack, no recursion limit), one `RootScanner` per root on a
  `ThreadPoolExecutor` (scandir/stat are I/O-bound and release the GIL; processes would need a second writer path and
  pickling for no gain), each sends ordered op batches (≤ 500 ops or 0.5 s) to a bounded queue (64 batches,
  back-pressure) → **one** `BatchWriter` thread, `BEGIN IMMEDIATE` … `COMMIT` every 5,000 rows or 1 s, 64 MB page cache
  on that connection only (+20 % insert speed). Ops are applied in order (delete subtree before re-insert).
- **Incremental rescan:** a folder's mtime changes when an entry is created, deleted or renamed in it. If the mtime
  read from the folder itself equals `dir_state.mtime_ns` and that recording is not racy (`mtime < scanned_at − 2 s`,
  covers FAT's 2 s resolution), the folder is not listed: its child folders come from the index and are stat'ed.
  Otherwise it is listed and diffed against its indexed children (upsert new/changed, delete vanished; a vanished
  folder deletes its subtree by `path` range). `dir_state` is written after the folder's rows, in the same ordered
  stream, so a cancel or crash never marks a half-listed folder as done. Not detected incrementally: in-place edits
  (size/mtime of a file in an unchanged folder) → watchdog (P4.1b) or `full_scan()`. mtime comes from `os.stat(folder)`,
  not `DirEntry.stat()`: on NTFS the parent's copy is updated lazily (GOTCHAS).
- **Skips:** symlinks and Windows reparse points (junctions) are indexed as entries but never followed; an
  `(st_dev, st_ino)` set guards bind-mount loops; `PermissionError`/`OSError` per folder or entry → `errors += 1`;
  names that cannot be UTF-8 (lone surrogates) → counted and skipped; deny-list (below) never stored.
- **Query (bounded work):** tier 0 exact name (`name = ?`, NOCASE index), tier 1 name prefix (index range
  `[q, q+U+10FFFF)`), tier 2 name contains (FTS phrase per word, `ORDER BY rowid DESC LIMIT cap`, bm25 computed only
  on those rows), tier 3 path contains (only if < `limit` so far: up to 50 folders whose name matches a word, then
  rows below them via the `path` range whose path has every word). Words split on whitespace and `/` `\`; 1–2 char
  words filter by `LIKE` inside tier 2; a 1–2 char query uses tiers 0–1 only. Order: tier, then shorter name (0–1) /
  bm25 (2) / folder bm25 (3), then newest mtime. Filters (`ext`, `modified_after`, `root`) are post-filters written
  with unary `+` so they never drive the plan. **Time budget:** tiers 1–3 run under a deadline (default 40 ms) via
  SQLite's progress handler; a tier cut short keeps the rows it produced (newest first). Exact-name lookups always run.
- **Reused / ported:** nothing ported. OpenJarvis (`connectors/store.py`, `hybrid_search.py`, commit 2e3203b) only has
  content-chunk FTS (porter tokenizer, bm25 over all matches); its RRF fusion is for P4.3. The pragmas are copied from
  `app/db/sqlite_tuning.py` (SPEC-P0.3) because the package may not import `app.db`.

## Deny-list (`DEFAULT_DENYLIST`, configurable via `DenyList.extended()`)
Files never stored (FINAL_PLAN §6.3 item 4 + common secrets): `.env`, `.env.*`, `*.pem`, `*.key`, `*.p12`, `*.pfx`,
`credentials.json`, `token.json`, `.netrc`, `.pgpass`, `.git-credentials`, `id_rsa`/`id_dsa`/`id_ecdsa`/`id_ed25519`,
password-manager databases/exports (`*.kdbx`, `*.kdb`, `*.1pux`, `*.1pif`, `bitwarden_export*`, `lastpass_export*`,
`*password*.csv`, `logins.csv`), and `pagefile.sys`/`hiberfil.sys`/`swapfile.sys`. Folders never walked: VCS and tool
caches (`.git`, `node_modules`, `__pycache__`, …), `$Recycle.Bin`, `System Volume Information`, `.ssh`, `.gnupg`,
`Windows\WinSxS`/`Installer`/`SoftwareDistribution`/`Temp`, `AppData\Local\Temp`, browser/INet caches, macOS
`Library/Caches`, `/proc`, `/sys`, `/dev`, `/run`, `/System/Volumes`, …

## Concurrency, caching, performance
- Threads: one per root (≤ `max_workers`) + one writer; reads use one connection per calling thread (WAL: queries run
  while the writer commits). All scans/rebuilds/root removals serialized (`ScanBusy`). RAM: the writer's 64 MB cache
  exists only during a scan.
- Budgets and measurements: see "Measured" (filled from `backend/scripts/bench_search_index.py`).

## Measured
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

## Security and privacy
Paths and names only, never contents. Secrets in the deny-list are never written to `search.db`; credential folders
are not walked. The index lives in the data root (SPEC-000), so `wipe` removes it. No identity here: desktop mode has
one local user; P4.5 serves it behind `get_current_user`. Query text is bound as a parameter and quoted as an FTS5
phrase (no FTS syntax injection); `LIKE` wildcards are escaped.

## Tests (`backend/tests/test_search_index.py`)
Schema + pragmas + version · migration hook (new version once, newer file refused, failed migration rolled back) ·
roots CRUD + overlap + not-a-directory + unknown · drive discovery injection · deny-list (secrets, noise dirs, path
globs) + configurable · permission error counted · missing root keeps rows · symlink/junction loop not followed ·
unicode + 120-level nesting · undecodable name (POSIX) · parallel roots (barrier: 3 threads at once) · progress ·
cancel + resume · `ScanBusy` · unchanged rescan writes nothing · add/rename/delete · racy dirs re-listed · full rescan
+ rebuild · dir replaced by file · ranking tiers + recency · case + every word · ext/mtime/root filters · short
queries · words across folders and separators · FTS/LIKE special characters · highlights/snippet · budget · empty
and invalid input · queries during a scan · writer flush by rows and by time, op order + subtree delete, failure
reaches producers. Boundary: `tests/test_package_boundaries.py` (`search`: stdlib only).

## Acceptance criteria
- [x] Self-contained package; boundary test entry; no new dependencies; not wired into the app.
- [x] Own `search.db` with the SPEC-000 pragmas, FTS5 trigram, schema version + migration hook.
- [x] Parallel scan (thread per root), bounded queue, one batched writer, incremental rescan, deny-list, symlink
      loops, permission errors counted, cancellable, progress callback.
- [x] Ranked query with filters, short-query fallback, highlights and snippet.
- [x] Benchmark script; numbers recorded here, in SEARCH.md and in the commit.
- [x] Query p95 < 50 ms on 1M realistic rows (44.9 ms) and a real drive (41.7 ms); worst case 53.9 ms, budget-bounded.
