# SPEC-P4.4: Plain-language file search

**Step:** P4.4 · **Status:** done · **FINAL_PLAN:** §6.4 item 3 ("invoice PDF from last month" → filters +
query; plain search without a key) · **Needs:** P4.1 (filename index), P4.5 (Search API / panel) · **Decision:**
D-55

## Goal
Typing "invoice pdf from last month" in Search → Files finds PDFs modified last month whose name has "invoice". It
works without any API key; with a model it also understands phrasings the rules miss. The panel always shows what
it understood, and the user can switch it off for a query.

## Non-goals
Contents mode (already meaning search over embeddings); voice; size filters; folder words ("in Downloads", later);
the `search` extension's tool (the agent writes its own arguments).

## User flows
1. Type "pdfs from last week" → chips "PDF · last week" appear as you type. The results are the newest PDFs modified
   last week (there are no name words, so this is a listing by filter).
2. Type "invoice pdf from last month" → the name "invoice", PDF, last month.
3. Press Enter with a model configured → the model reads the text ("the slides I made for the board in March") →
   chips update, marked "AI". If it fails or answers something invalid, the rules result stays.
4. "Search the exact text" → no understanding for this text (the old literal search). It resets when the text
   changes.
5. Text the rules don't understand ("budget 2026") → a normal name search, no chips.

## Contract
- `app/search/nlq.py` (pure; no config import):
  - `SearchIntent(query, types, exts, after, before, time_label, source)`. `types` are group names, `exts` are
    extensions named directly, `after` / `before` are local dates (`before` exclusive), and `source` is `rules` |
    `model` | `plain`.
  - `TYPE_GROUPS`, a fixed map of group name to extensions:
    | Group | Extensions |
    |---|---|
    | `pdf` | pdf |
    | `word` | doc, docx, odt, rtf |
    | `spreadsheet` | xls, xlsx, ods, csv |
    | `presentation` | ppt, pptx, odp, key |
    | `image` | png, jpg, jpeg, gif, webp, heic, bmp, svg |
    | `video` | mp4, mov, mkv, avi, webm |
    | `audio` | mp3, wav, flac, m4a, ogg |
    | `archive` | zip, 7z, rar, tar, gz |
    | `text` | txt, md |
    | `code` | py, js, ts, tsx, java, c, cpp, cs, go, rs, rb, php |
  - `parse_rules(text, today) -> SearchIntent`:
    - Type words (pdfs, word docs, excel, spreadsheets, slides, photos, screenshots, videos, music, zip …) and bare
      extensions (`docx`, `.py`).
    - Times: today, yesterday, this / last week (weeks start Monday), this / last month, this / last year,
      last|past N days|weeks|months, a month name (its most recent past occurrence, this month included), and a
      four-digit year from 2000 to the current year.
    - Filler words ("find", "my", "the", "from", "files" …) are dropped only when something was understood.
    - Nothing understood → `source: plain` and the text unchanged.
  - `model_prompt(today)` lists the groups and today's date; `from_model(reply, text, today)` accepts the reply only
    if:
    - the types are known groups,
    - the dates are ISO dates with `after < before`, and neither is in the future,
    - every query word appears in the user's text.
    Otherwise `None`, so the rules result is kept.
  - `intent_dict(intent)` → `{query, types, exts, after, before, labels, source}`; `labels` are human chips, e.g.
    "PDF", "last month", "since 3 Mar 2026".
- `app/core/search_understanding.py`: `SearchUnderstanding(ask)`, where `ask` is `llm.ask_json` (one JSON-mode call;
  P0.5 swaps the provider under it). `understand(text, use_model)`: rules always; the model only with `use_model` and
  a key, its accepted answers cached 10 min per (text, today); any exception → the rules result.
- `app/search/query.py`:
  - `QueryOptions.modified_before` (exclusive); `_filters` adds `+f.mtime_ns < ?`.
  - Empty text with at least one filter → newest-first listing under its own 0.25 s budget.
  - Empty text without filters → `[]`, as before.
- `index.SearchFilters.modified_before`; `FileSearch.search(query, limit, filters)`.
- API:
  - `GET /api/v1/search/understand?q=&model=false` → the intent dict plus `model_available` (a Groq key is set). With
    `model=true` and a key, the model is tried. No key or any failure → rules. Desktop only, auth; the text is not
    logged.
  - `GET /api/v1/search/files`:
    - gains `exts=pdf,docx` (≤ 20), `after` and `before` (epoch seconds);
    - `q` may be empty when a filter is given (422 when both are missing);
    - `ext` stays for compatibility.
- api-client: `search.understand(text, model)` and `search.files(text, {limit, exts, after, before})`.
- Desktop, Files mode:
  - `useIntent(settled)` calls understand on the settled text (rules, cheap); Enter calls it with `model: true`.
  - Chips plus "Search the exact text"; results use the intent's query and filters.

## Edge cases
- "pdf" alone → the PDF type, empty name → newest PDFs. "report.pdf" → a name search (a dot inside a word is not a
  type).
- "march" in April → 1 March to 1 April this year; "march" in February → March of last year.
- "last 0 days" / "last 999 months" → clamped to 1 day … 120 months.
- Several types ("pdf or word") → their extensions together.
- The model invents a word ("invoice" when the text says "bill") → rejected, rules kept.
- A model reply with a future date, or after ≥ before → rejected.

## Performance
- Rules: pure Python, < 1 ms.
- Understand plus the files query on every settled keystroke: two local requests (150 ms debounce).
- Model: only on Enter, cached.
- Filters-only listing: bounded at 0.25 s by the existing VM-step budget.

## Security and privacy
- Search text goes to the model only when the user presses Enter and a key is set (D-55). Rules need nothing
  external.
- The model's reply is untrusted: only known groups, valid dates and words the user typed are used. No paths and no
  SQL come from it.
- Queries are not logged.

## Tests
- Rules: every type word, a bare extension vs "report.pdf", every time phrase including week starts / month
  wrap / year bounds / clamps, filler dropping, plain text untouched.
- Model: valid reply accepted; unknown type, bad or future dates, invented words, and an exception each fall back to
  `None`; cached.
- Query: `modified_before`; filters-only listing newest first; empty text without filters → `[]`.
- Filters-only listing reads the `(ext, mtime_ns)` index newest first, one walk per type (`(mtime_ns)` when there is
  no type), so it costs `limit` rows per type: the first version sorted the whole name index, which on a 1.6M-file
  index ran out of its 0.25 s budget and listed nothing. Both indexes come from search.db schema v2 (one-time
  `CREATE INDEX` at startup, ~12 s on 1.6M rows).
- API: understand (rules; model only with `model=true` and a key, via a fake `ask`), files with exts / after / before
  and with an empty q, 422 without q and filters.
- Desktop: chips from understand, Enter asks the model, "Search the exact text" turns it off, results requested with
  the intent's filters.

## Acceptance criteria
- [x] "invoice pdf from last month" finds last month's PDFs named invoice, without any key.
- [x] "pdfs from last week" lists last week's PDFs, newest first.
- [x] With a key, Enter refines the understanding; invalid model output never changes the search.
- [x] The panel shows what was understood and can search the exact text instead.

## Results
- Backend: `tests/test_search_nlq.py` 63 tests (every type word, extensions vs "report.pdf", 19 time phrases, month
  wrap / year bounds / clamps, fillers; 10 invalid model replies; model only on request, cached, failure keeps the
  rules and is not logged; `modified_before`, newest-first listing; `/understand` and `/files` filters / empty q /
  422). With `test_search_api`, `test_search_index` and `test_package_boundaries`: 119 passed, 1 skipped; ruff clean.
- api-client 17 (understand + files filters URLs); desktop check 117 (Search panel: chips, filters sent as local
  midnights, Enter → model + "AI", exact text resets with new text, understanding failure → text as typed;
  `fileRequest` unit tests).
- The model is reached through `llm.ask_json` (Groq) because P0.5 is not done; P0.5 replaces the provider beneath
  it, with nothing to change here.
- Not done: folder words ("in Downloads"), size filters; the `search` extension tool still takes its own arguments.
