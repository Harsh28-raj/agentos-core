# SPEC-P4.5: Search extension + instant results UI

**Step:** P4.5 · **Status:** done · **FINAL_PLAN:** §6.3 · **Architecture:** SPEC-P4.1, P4.1b, P4.3, D-46

## Goal
The user (and the assistant) can find files: by **name or path on every fixed drive** (P4.1 filename index, kept current
by the P4.1b watcher and rescan job) and by **words or meaning inside the chosen folders** (P4.3 content index). A Search
panel shows results as you type and opens a file or shows it in its folder. A `search` built-in extension gives the
agent the same two searches as read-only tools.

## Non-goals
- Plain-language filters ("PDFs from last month"): P4.4. The eval set: P4.6.
- Opening a document at the matching chunk (needs per-app support); the snippet shows the match instead.
- List virtualization: results are capped (50 files, 20 documents), so the list stays small.

## Backend
- `app/core/file_search.py`: `open_file_search(platform)` opens `FileIndex(<data>/search.db)`, registers every fixed
  drive (`discover_roots()`) when no root is registered yet, starts the `IndexWatcher` (live updates) and, when the
  index is empty, an initial scan in a background thread (cancelled on shutdown); `FileSearch.job()` is the P4.1b
  `RescanJob` (6 h, full weekly, marker `search-full-scan.txt`); `search(query, limit, ext)`; `status()`.
  Desktop + scheduler only (like content search; off on servers: it would index the server's disks).
- `app/core/search_paths.py`: `SEARCH_DB`, `CONTENT_DB` names and `search_db_path()` / `content_db_path()`, shared by
  the core and the extension context.
- `app/search/results.py` (inside the self-contained package): `file_result_dict(SearchResult)` and
  `content_hit_dict(ContentHit)`: one JSON shape for the API and the extension.
- `app/routers/search.py` (desktop only, `get_current_user`):
  - `GET /api/v1/search/files?q=&limit=50&ext=` → `{results: [...], available, reason}`.
  - `GET /api/v1/search/content?q=&limit=20` → `{results: [...], available, reason, keyword_only}`.
  - `GET /api/v1/search/status` → files/folders indexed, roots with last scan, scanning flag; content documents /
    chunks / vectors, chosen folders, whether embeddings are available.
  - `POST /api/v1/search/open` `{path, action: "open" | "reveal"}` → 204. The path must be absolute, exist, and not
    be deny-listed (secrets are never opened from search); `open` refuses programs and scripts (`.exe`, `.bat`,
    `.cmd`, `.ps1`, `.msi`, `.lnk`, ... → 400 "use Show in folder"), `reveal` always works.
- `Platform.open_path(path)` / `reveal_path(path)`: Windows `os.startfile` (folders: a new `explorer.exe <folder>`, because a folder handed to the running Explorer opens behind the app) / `explorer.exe /select,<path>`; other OSes
  `Unsupported` until P7 (→ 501).
- Extension context: `search_db`, `content_db`, `ollama_base_url`, `embedding_model` (no secrets).

## Extension `extensions/search/` (core runtime, read-only)
`search_files(query, limit=10, ext=None)` and `search_content(query, limit=10)`: same JSON as the API. The extension
opens the databases read-only in its own process (queries only; the core is the only writer).

## Desktop `features/search/`
Search box (autofocus, 150 ms debounce, Esc clears), Files / Contents tabs, results with name, folder, size, modified
date (files) or snippet + "matched by keyword/meaning" (contents), Open and Show in folder buttons, status line
(how many files indexed; "indexing…" while the first scan runs; "keyword only: start Ollama for meaning search").
`api-client`: `search.{files, content, status, open}`.

## Security and privacy
Desktop only, behind the local token. The filename index never stores deny-listed files (P4.1) and never reads
contents; content search covers only chosen folders. `open` never runs programs or scripts and refuses deny-listed
paths. Queries are not logged.

## Tests
Results dicts; file search wiring (temp root via injected drive listing, initial scan, search, job, status, shutdown
stops the watcher); router (desktop only, auth, files, content keyword-only, status, open/reveal checks: relative,
missing, deny-listed, program refused for open, reveal allowed, unsupported → 501); extension stdio round trip with
both tools over temp databases; no config import; desktop panel (debounce, tabs, open/reveal calls, status text).

## Acceptance criteria
- [x] Filenames on all fixed drives are indexed on first start and kept current; the panel finds them as you type.
- [x] Content results come from the chosen folders, keyword-only without Ollama.
- [x] Open / Show in folder work from the panel; programs are never launched.
- [x] The agent can search through the `search` extension.

## Results
- 14 backend tests (`tests/test_search_api.py`: wiring with a real first scan and a real watcher, API, open checks, the
  extension over stdio), the D-46 config guard now covers `search_ext`; 4 panel tests (`SearchPanel.test.tsx`).
- Not run by hand: opening Explorer from the panel on the owner's machine (it opens windows); covered by the API
  tests with a recording platform. Check it once in the installed app.
