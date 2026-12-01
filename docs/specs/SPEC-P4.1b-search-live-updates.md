# SPEC-P4.1b: Live filename-index updates (watchdog) + scheduled rescan

**Step:** P4.1b · **Status:** done · **FINAL_PLAN:** §6.3 item 1 · **Decisions:** D-33 · **Builds on:** SPEC-P4.1, SPEC-P1.8

## Goal
The filename index follows the disk within about a second of a change (create, edit, rename, delete, folder move),
and a scheduled rescan catches anything missed (app closed, lost events).

## Non-goals
Wiring into the app lifespan and settings: P4.5 (no edits to `main.py`, `config.py`, `scheduler/lifespan.py`). Contents
and embeddings: P4.2/P4.3. NTFS USN journal: later.

## User flows
1. A file changes → watchdog event (observer thread) → path marked dirty → after the debounce window the path is
   reconciled with the disk → `FileIndex.apply(ops)` → the row is visible to `query()`. Measured: p50 ~740 ms.
2. A burst (copy of 2,000 files) → coalesced into ~1 write per window. Over `max_pending` dirty paths, an
   `EventsLostEvent` (Windows buffer / inotify queue overflow), a new folder over `walk_limit` entries or a dead
   observer → incremental `scan([root])` of that root (dead observers are also replaced).
3. A scan holds the scan lock → `apply()` raises `ScanBusy` → dirty paths are put back and reconciled after it.
4. Every 6 h (±10 min) the scheduler runs `RescanJob` → `scan()` incremental; when the marker file says the last full
   rescan is ≥ 7 days old → `scan(full=True)` (catches in-place edits made while the app was closed). App shutdown
   cancels the task → the scan's `cancel` event is set and the job waits for the thread.

## Contract (`app.search.watch`, `app.search.jobs`; not exported from `app.search`, so watchdog loads only when used)
- `IndexWatcher(index, *, deny=DEFAULT_DENYLIST, options=WatchOptions(), observer_factory=None)`; `start()`,
  `stop(timeout_s=10)` (both idempotent; stop joins the flush thread and every observer), `sync_roots()` (after
  `add_root`/`remove_root`), `is_running`, `stats: WatchStats(events, flushes, ops, rescans, last_flush_ms)`.
- `WatchOptions(debounce_s=0.5, max_pending=10_000, walk_limit=20_000, retry_s=1.0, health_check_s=5.0)`.
- `RescanJob(index, FullScanMarker(path), *, clock=time.time, options=RescanOptions())` with `async run()`; constants
  `RESCAN_JOB_NAME`, `RESCAN_INTERVAL_S`, `RESCAN_JITTER_S`, `FULL_RESCAN_EVERY_S`. P4.5:
  `scheduler.register(RESCAN_JOB_NAME, job, RESCAN_INTERVAL_S, RESCAN_JITTER_S)`.
- **Change to P4.1 code (why):** `FileIndex.apply(ops) -> WriterStats`. The watcher must write through the same single
  `BatchWriter` path and scan lock, and both are private to `FileIndex`. `_scan` now builds its writer with the shared
  `_new_writer()` (no behaviour change).

## Data model
No schema change. Writer ops reused as-is: `UPSERT`, `DELETE_TREE` (folder moves = delete old subtree + walk the new
one). `dir_state` is not touched (a changed folder is simply re-listed on the next incremental scan).
New file: the full-rescan marker (text, epoch seconds; path injected, e.g. `data/search.full-scan`).

## Design
- `_RootHandler` (observer thread): filters (opened/closed/attrib and folder "modified" events ignored, deny-list
  checked for the entry and every folder up to the root) and marks paths in `PendingChanges` (bounded; a path under an
  already dirty folder is skipped). Never touches disk or database.
- `ChangePlanner`: state-based reconciliation, shallowest path first: missing → `DELETE_TREE`; file → ancestors +
  `UPSERT` (ancestors first so `parent_id` is right even before the first scan reaches them); folder → `UPSERT` +
  bounded walk (`TooLarge` → rescan). Reuses scanner helpers `_descendable`, `_ext`, `_storable` (no copies).
- `IndexWatcher`: one observer per root (a failure stays local), one flush thread (debounce → health check →
  rescans → apply).
- `RescanJob`: no self-overlap (flag), `ScanBusy` retried 3× every 5 s then the tick is skipped, cancellation-safe.

## Performance (Windows 11, Python 3.14)
watchdog's emitters deliver events once per read timeout (1 s by default) → the observer uses `timeout=0.2`.
Event→row p50 1,534 → **738 ms** (0.5 s debounce + ~0.2 s delivery + ~13 ms write). Burst of 2,000 files: all rows in
2.9 s, 22 flushes, ≤ 63 ms per flush. Memory bounded by `max_pending` and `walk_limit`.

## Security
Deny-listed files are never written (checked on the event and on every walked entry); symlinks/junctions are indexed,
never followed. Paths only, no contents, no logging of file names beyond roots.

## Tests (`tests/test_search_watch.py`)
Create/modify/rename/delete within the window · folder rename + move in from outside · deny-list (`.env`,
`node_modules`, rename to `id_rsa`) · burst coalescing · overflow and `EventsLostEvent` → rescan · dead observer
replaced + rescan · changes during a scan applied after it · start/stop idempotent, threads joined · walk limit ·
job: incremental then weekly full, marker, no overlap, `ScanBusy` retry, cancel, real index.

## Acceptance criteria
- [x] Live create/modify/move/delete with debounce, coalescing, deny-list, bounded buffer.
- [x] Overflow / lost events / observer error → incremental rescan of that root.
- [x] No writes while a scan holds the lock; held-back changes applied after.
- [x] Scheduled incremental + weekly full rescan, no overlap, cancellable; FileIndex injected.
- [x] Package stays D-33 (stdlib + watchdog), watchdog 7.1.1 (Apache-2.0, no deps) pinned.
