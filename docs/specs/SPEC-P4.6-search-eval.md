# SPEC-P4.6: Search eval set

**Step:** P4.6 · **Status:** done · **FINAL_PLAN:** §11 "Search: right file in top 5 ≥ 80 % on eval set" ·
**Architecture:** SPEC-P4.1, P4.3, P4.5

## Goal
A repeatable number for "does search find the right file": 30–50 queries phrased the way people type them, run
against the real filename index and the real content pipeline, scored by rank. The same numbers on every machine, so a
ranking change can be judged before and after.

## Non-goals
- The user's real files (privacy, and numbers would differ per machine). The corpus is generated.
- Plain-language filters ("pdfs from last March"): P4.4 adds its own cases when it lands.
- Speed benchmarks (SEARCH.md "Numbers" has them).

## Design
- `backend/evals/search/corpus.py`: 30 named targets (finance, personal, work, media, downloads, code, college) and
  15 text documents with distinct contents, plus 600 seeded look-alike distractors (other months, vendors, drafts;
  never a target's exact name) and 60 filler notes; fixed mtimes. `build(root)`.
- `backend/evals/search/cases.json`: `{id, mode: files|content, query, expect, ext?, meaning?}`; 32 filename cases
  (two with an `ext` filter), 15 content cases sharing words with the file, 5 **meaning** cases sharing none (scored
  only when embeddings answer).
- `backend/evals/search/run.py`: builds the tree in a temp folder; `FileIndex` + scan; `ContentIndexer` with the real
  extraction workers, `HybridSearch` (Ollama embeddings with `--ollama` when it answers). Reports hit@1, hit@5, MRR per
  mode and overall, misses with their top 5, skipped cases; `--json`, `--out`. Exit 1 below the target. The temp
  folder is deny-listed as noise by default, so the eval's deny-list drops only the noise-path rules.
- Test (`tests/test_search_eval.py`): cases valid, corpus deterministic, scoring maths, and the filename part meets the
  target in CI (≈ 1 s; the content part takes ~12 s of worker start-up and extraction, so it runs by hand).

## Acceptance criteria
- [x] 30–50 scored queries; the right file in the top 5 for ≥ 80 % (keyword-only).
- [ ] Meaning cases scored with Ollama (owner: install Ollama, `ollama pull nomic-embed-text`, then
  `python -m evals.search.run --ollama --out evals/results/search.md`).

## Results (`backend/evals/results/search.md`, keyword-only)
| Mode | Cases | hit@1 | hit@5 | MRR |
|---|---|---|---|---|
| files | 32 | 94 % | 97 % | 0.96 |
| content | 15 | 100 % | 100 % | 1.00 |
| overall | 47 | 96 % | 98 % | 0.97 |

One miss: `statement` (pdf only) ranks five shorter look-alike names (`statement-review-v6.pdf`, …) above
`hdfc-statement-2024-11.pdf`: a one-word query with many equal matches is ambiguous; P4.4's filters (bank, month)
are the fix, not ranking. Content cases share words with their files by design; the meaning cases are the real test
of the hybrid ranking and are still unscored here.
