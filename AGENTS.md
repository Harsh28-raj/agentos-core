# AGENTS.md: instructions for Codex and other coding agents

This repo was built with Claude Code; its guide is [CLAUDE.md](CLAUDE.md). **Read CLAUDE.md first: every rule in it
applies to you too.** This file adds the owner's working preferences that were kept outside the repo.

## Read before any step (in this order)
1. [CLAUDE.md](CLAUDE.md): commands and the 5 rules that must never be broken.
2. [docs/RULEBOOK.md](docs/RULEBOOK.md) and [docs/CODING_RULES.md](docs/CODING_RULES.md): mandatory (SOLID, clean,
   reusable code; CODING_RULES §10 self-review before every commit).
3. [docs/STATUS.md](docs/STATUS.md) (Hand-off section = what to do next), the step's row in
   [docs/STEPS.md](docs/STEPS.md), [docs/GOTCHAS.md](docs/GOTCHAS.md), and the step's spec in [docs/specs/](docs/specs/).
4. [docs/FINAL_PLAN.md](docs/FINAL_PLAN.md) is the single source of truth for what we build. Read other docs only when
   the step touches them ([docs/README.md](docs/README.md) maps tasks to docs). Do not read the whole codebase.

## Owner preferences
- **Explain before each task:** a few lines on what the step does, the state before, the state after. Then work.
- **Branch:** all work lands on `build/desktop-v1`. No pull requests. Never commit to `main`.
- **One step = one commit** after checks are green: message `P1.5: <what>` with a body (what, why, numbers)
  ending with an attribution line for the agent that wrote it. **Push once per batch of steps** (owner, 2026-12-06:
  CI minutes are limited); never push a hash-only commit alone, put a step's hash in the next commit.
- **Pull first:** `git pull --rebase --autostash origin build/desktop-v1` before starting and before pushing.
- **Claim before coding** when other sessions run: add a row to STATUS.md "Claims", set the step to 🔵 in STEPS.md,
  commit + push. Parallel sessions each use their own worktree:
  `git worktree add ../agentos-wt/<step> -b step/<step> origin/build/desktop-v1`. Touch only the step's "Owns" paths.
- **Spec first:** `docs/specs/SPEC-<step>-<slug>.md` from the template in docs/specs/README.md, then tests, then code.
- **Test what changed, not everything:** lint/typecheck always; only the changed tests; the full suite only for shared
  core, dependency changes and migrations (RULEBOOK §7). Never push red.
- **Python 3.11 is the main Python** (D-43): `py -3.11 -m venv .venv` in `backend/`. New dependencies: latest stable,
  pinned exactly, and they must install on 3.11.
- **Finish a step:** spec done, docs synced, STEPS.md ✅ + commit hash, STATUS.md (remove claim, add Done-log row,
  update Hand-off), new traps in GOTCHAS.md.
- **This machine is often loaded** by other sessions: check CPU before measuring anything, and build Rust with
  `cargo -j 2` when memory is short (GOTCHAS).
