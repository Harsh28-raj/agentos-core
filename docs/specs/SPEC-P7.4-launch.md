# SPEC-P7.4: Launch: rename, docs, eval numbers, demo

**Step:** P7.4a (prep) and P7.4b (rename) · **Status:** P7.4a done; P7.4b waits for the owner's name, the final
eval run and the demo · **FINAL_PLAN:** §7 phase 7 (docs, launch kit, demo video, eval numbers in README) ·
**Decision:** D-31 (one name constant), D-20 (launch kit)

## Goal
The repository is ready for a public v1.0: the README says what the desktop app does and how to install it, and the
rename to the final product name is a mechanical, checkable change rather than a hunt through the repo.

## Non-goals
Choosing the name or logo (owner); recording the demo video (owner); running the evals (P0.2 / P0.7); renaming
stored identifiers (D-31: thread-key prefix, `ai_usage.source`, the desktop user's email, browser keys).

## P7.4a: prep (this commit)
- `backend/scripts/brand_places.py`: the rename inventory outside `backend/app` (which `tests/test_brand.py`
  guards). Every tracked file that contains `brand.NAME` must match one `Place(pattern, category, note)`;
  categories: `brand` (set the new name), `build` (sidecar / image / binary names, renamed together), `stored`
  (keep), `repo` (only if the GitHub repository is renamed), `prose`. Docs, Markdown, tests, migrations and the
  lock file are skipped. `python scripts/brand_places.py` prints the checklist and exits 1 on an unlisted file.
- `tests/test_brand_places.py`: the real repo has no unlisted file; an unlisted file is reported; skipped paths,
  binaries and missing files are ignored.
- Desktop shell: `brand::DISPLAY_NAME` for the tray's "Show …" item and the window error messages (they were the
  only literal names left in the shell).
- README rewritten for v1.0: desktop first (features, install, how it is built, evals, build from source), server
  mode second. The agent eval table sits between `<!-- eval-numbers -->` markers for P0.2 / P0.7.
- CONTRIBUTING: desktop / pnpm setup and checks.

## P7.4b: rename and launch (needs the owner)
1. Owner picks the name (display name, lower-case CLI / folder name, env prefix) and the logo.
2. Run `python scripts/brand_places.py`; change every `brand` and `build` place, then `backend/app/core/brand.py`
   (add the old prefix to `LEGACY_ENV_PREFIXES`); keep `stored` ones. Rebuild the sidecar and the installer.
3. Moving `~/.agentos` and the Tauri identifier means existing installs need a data move on first start: specify it
   then (not needed before the first public release).
4. Search and replace the display name in docs, except the decision log and the Done log (history).
5. Final eval numbers between the README markers (P0.2 rerun, P0.7); the demo video link in the README.
6. `python scripts/brand_places.py --name agentos` should then list only `stored` places.

## Tests
`tests/test_brand_places.py`, `tests/test_brand.py`; `cargo clippy` / `cargo test` for the shell.

## Acceptance criteria
- [x] Every file outside `backend/app` that holds the name is listed with what a rename does with it; a new one
  fails a test.
- [x] The shell's user-facing strings read `DISPLAY_NAME`.
- [x] README and CONTRIBUTING describe the v1.0 desktop app.
- [ ] Renamed (P7.4b, owner's name).
- [ ] Final eval numbers and demo in the README (P7.4b).
