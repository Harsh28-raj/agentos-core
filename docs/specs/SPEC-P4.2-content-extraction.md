# SPEC-P4.2: Content extraction and chunking

**Step:** P4.2 · **Status:** done · **FINAL_PLAN:** §6.3 · **Builds on:** SPEC-P4.1

## Goal and non-goals
Prepare text from the folders the user chose for local content search: authorized bounded file reads, extraction
(text/code, PDF, DOCX, PPTX, XLSX) in isolated worker processes with hard time and memory limits, a content-hash
cache, and bounded chunks with source offsets. Substeps a–g below. Non-goals: storing or ranking chunks, embeddings
(P4.3), choosing folders in settings and the search UI (P4.5), OCR, legacy binary Office formats.

## Contract
`chunk_text(text, options=ChunkOptions()) -> list[TextChunk]`: each chunk has its exact text and half-open source
character offsets. Chunk contents are source slices in order, cover all input, and may overlap. Empty input returns
no chunks. Each chunk respects a hard character and whitespace-token limit. Splits prefer paragraph, sentence,
then whitespace boundaries where possible, with a hard split for long unbroken text. Options reject invalid limits.

`extract_text(data, kind, limits=ExtractionLimits()) -> str` accepts `text`, `pdf`, `docx`, `pptx` or `xlsx`, enforces input/output and PDF
page limits, and raises `ExtractionError` with a safe message for unsupported, encrypted or invalid input. It does
not read paths: future workers must authorize chosen roots and safely read bounded files before calling it.

## Design, security and performance
The chunker and byte extractors perform no file I/O or network access. The cache does local SQLite I/O. No new
dependencies. Adapt the paragraph/sentence/bounded splitting idea from OpenJarvis
`src/openjarvis/connectors/chunker.py`, commit `2e3203b`, Apache-2.0; attribution in NOTICE. Offsets are Python
Unicode code-point offsets, never byte positions. Progress must be guaranteed even with large overlap or long tokens.
Content is returned only to the caller and is not written to the filename index. PDF parsing runs in the calling
process; the host must run it in a bounded worker process and handle third-party parser diagnostics safely before
accepting untrusted documents.

## Tests and acceptance for P4.2a
- [x] Empty and whitespace inputs, exact source offsets, coverage and overlap.
- [x] Character/token limits, long unbroken text, non-ASCII characters, and invalid settings.
- [x] Search package boundary and local backend lint pass. The remainder of P4.2 stays incomplete.

## Tests and acceptance for P4.2b
- [x] Extract UTF-8 and a text-bearing PDF, including multiple pages, with deterministic output.
- [x] Reject malformed input, encryption, unsupported kinds, and input, output and PDF page limit violations.
- [x] Local lint and focused tests pass; document that worker isolation and other formats remain incomplete.

## P4.2c: Office formats

The `lxml` wheel used by the candidate Word and PowerPoint libraries reports an LGPL iconv component, disallowed by
RULEBOOK §6. `openpyxl` also has a transitive Python-license component outside the explicit allow-list. Neither
dependency was added. A standard-library OOXML reader supports basic transitional `docx`, `pptx`, and `xlsx` text from supplied bytes.
It reads body paragraphs and tables, slide paragraphs in presentation order, and workbook cell values in sheet order
(including shared and inline strings). Formatting, images, notes, headers, formulas without cached values, and legacy
binary formats are outside this substep. No external relationships, macros, file-system paths, or network are followed.

Preflight rejects encrypted ZIP entries, duplicates, oversized archives, excess entries and excess uncompressed bytes;
XML containing DTD/entity declarations or NUL (UTF-16 without a BOM) is rejected, as is any compression other than
stored / deflate; a part is never unpacked past its declared size. Output characters and document units are bounded. Relationship
targets must resolve to internal package paths. All parser errors become user-safe errors. Archive preflight does not
replace worker time/memory caps: authorized file reads and hard worker isolation remain required before integration.

- [x] Extract Word paragraphs and tables, PowerPoint text in slide order, and Excel shared/inline/cached values.
- [x] Reject malformed archives/XML, external/traversal relationships, DTDs and archive/output/work-limit violations.
- [x] Focused local tests and lint pass; no new dependency and no CI run.

Real-file smoke: upstream `python-docx` `tests/test_files/test.docx` (blob `c35398c`), `python-pptx`
`tests/test_files/test.pptx` (blob `3ba7517`), and XlsxWriter `xlsxwriter/test/comparison/xlsx_files/array_formula01.xlsx`
(blob `41acd0a`) extracted 47, 37 and 17 characters respectively. Fixtures were read locally for the smoke test and
are not committed. The parser is not a full OOXML renderer and has not been connected to user file processing.

## P4.2d: Extracted text cache

Store extracted text in a dedicated rebuildable SQLite file under the host-supplied `cache/` directory (SPEC-000),
never in the filename index. The key hashes source bytes, document kind, extraction revision and all extraction limits;
changing any invalidates the entry. Bump the revision when parser behavior or dependency versions change. A caller
must only cache content already authorized for indexing and must never
submit deny-listed files. Cache text is private local user data and is not logged.

The cache bounds stored UTF-8 text bytes and entry count, evicts least-recently-used entries, and skips oversized values.
SQLite WAL and immediate transactions serialize concurrent writers; operations are blocking and must run in a worker
thread or process. Deleting this rebuildable cache never deletes original files. The byte budget applies to text payloads,
not the SQLite file or WAL overhead. An unknown newer schema is refused.

- [x] Identical content/settings hit across cache instances; changed content, kind, revision or limits miss.
- [x] Count and byte limits, LRU eviction, oversize bypass, UTF-8 byte accounting, and concurrent access are tested.
- [x] Newer schemas and unrelated databases are refused; local lint, focused tests, and package boundaries pass.

## P4.2e: Cached extraction (superseded by P4.2g)

The first version was a blocking `extract_cached(data, kind, cache)` that parsed in-process. P4.2g replaced it with
`ContentExtractor`, which keeps the same cache rules: kind and input limits are checked before the cache, the key
covers bytes, kind, limits and `extraction_revision(kind)` (adds the installed `pypdf` version for PDF), cached values
over the current output limit are ignored, and failures are never cached.

## P4.2f + g: Isolated workers, authorized reads, one entry point

**Workers (`worker.py`, `isolation.py`).** The first pool used `ProcessPoolExecutor`, which cannot stop one stuck
task or cap its memory. It is replaced by `ExtractionPool(PoolOptions, handler=extract_text)`: `max_workers`
long-lived spawned processes, each serving one request at a time over a pipe, started on first use.
- Hard per-task timeout (`task_timeout_s`, 30 s): no answer in time → the worker is killed and replaced on next use.
  It counts only the document: a new worker first answers "ready" (start-up, up to 60 s, is not charged to the task).
- Memory cap (`memory_limit_bytes`, 768 MiB): Windows puts each worker in its own Job Object through `ctypes`
  (`JOB_OBJECT_LIMIT_PROCESS_MEMORY`, below-normal priority, kill-on-close) **before** any document is sent; POSIX
  workers set `RLIMIT_AS` and `nice(10)` themselves. macOS ignores `RLIMIT_AS`: there the timeout and input/output
  limits are the bounds. A `MemoryError` answers `fatal` and the parent replaces the worker.
- A crash or kill gives `ExtractionError("Could not read the document.")` and the next request gets a fresh worker.
- Workers disable `logging` and `warnings`: parser diagnostics can quote document text and would reach the app log.
  Unexpected exceptions become the same generic safe message (no parser details).
- Bounded admission (`max_pending`): full → `ExtractionBusy` at once. A cancelled caller keeps its slot until its
  worker finishes. `close()` kills running requests, waits for them and stops every worker.

**Authorized reads (`files.py`).** `FileAccess(chosen_folders, deny).read(path, max_bytes)`: resolves links, refuses
paths outside the chosen folders (and the folder itself), deny-listed folders below the chosen root or secret file
names (`denylist.py`), unsupported types (`kind_for`), non-regular files and missing files (`FileNotAllowed`); reads
at most `max_bytes + 1` and refuses larger; checks that the opened file (`fstat` device + inode) is the one authorized.

**Entry point (`pipeline.py`).** `ContentExtractor(access, cache, pool, ContentOptions).extract_file(path)` →
`ExtractedDocument(path, kind, chunks, cached)`. File and SQLite work run in threads, parsing in the pool.

- [x] Hung parser killed at the timeout and replaced; crash recovery; 1 GiB allocation stopped by a 256 MiB cap
  (Windows Job Object; Linux in CI) and the next request works; safe messages only.
- [x] Busy admission, slot kept after caller cancellation, prompt `close()` with a running request, invalid input
  rejected without starting a worker; real `extract_text` in a real spawned worker.
- [x] File access: chosen folder only, traversal, link escape (skipped on Windows without symlink rights), deny-listed
  folder, secret name, unsupported type, directory, missing file, size bound; suffix → kind map.
- [x] Pipeline: chunks, cache hit without parsing, changed bytes re-extracted, oversized cached value ignored,
  failures not cached, refused files never parsed, PDF revision follows the parser version.
- [x] 140 search tests pass (2 skipped), lint clean, Python 3.11. The frozen `agentosd` (spawn + `freeze_support`) is
  verified with the P1.9 installer smoke test.
