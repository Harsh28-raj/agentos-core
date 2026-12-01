# Status (live)

Update this file in the same commit as every step. Plan: [STEPS.md](STEPS.md) · rules: [RULEBOOK.md](RULEBOOK.md) ·
lessons: [GOTCHAS.md](GOTCHAS.md) · what we build: [FINAL_PLAN.md](FINAL_PLAN.md).

**Updated:** 2026-12-02 · **Integration branch:** `build/desktop-v1` (based on `feat/create-agent`, which is
`origin/main` + the unpushed `create_agent` migration a0a4f4a) · **Phase:** 0 → 1

## Now

| Session | Step | Branch / worktree | Started |
|---|---|---|---|
| main session | P0.1 workflow docs ✅ → next P0.3, then P1.1 | `build/desktop-v1` in `e:\agentos-core` | 2026-12-02 |

## Claims (parallel sessions write a row here, commit + push, before starting)

| Step | Session name | Worktree | Claimed |
|---|---|---|---|
| — | | | |

## Ready to start now (deps met)

P0.3 SQLite tuning · P0.4 NOTICE + REFERENCES · P0.6 non-LLM dependency refresh · P1.1 desktop scaffold.
P1.1 unlocks P1.2 / P1.3; P0.3 unlocks P1.8.

## Blocked

| Step | Why | Unblocks when |
|---|---|---|
| P0.2 `create_agent` "after" eval | Groq daily quota; 6/45 done, resume with `python -m evals.run_evals --run after --pin-primary` from `backend/` (state in untracked `evals/results/after.json`) | The owner allows quota use; same model per case as the baseline (44/45) |
| P0.5, P0.7 | Need P0.2 | — |

## Needs owner review before `build/desktop-v1` is merged into `main`

- a0a4f4a `create_agent` migration (D-38): merge only if the P0.2 eval shows no regression vs baseline 44/45.

## Done log

| Date | Step | Commit | Note |
|---|---|---|---|
| 2026-12-02 | P0.1 | (this commit) | RULEBOOK, STEPS, STATUS, GOTCHAS, specs chain, SPEC-000 |
