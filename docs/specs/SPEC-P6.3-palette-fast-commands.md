# SPEC-P6.3: Command palette + fast commands without AI

**Step:** P6.3 · **Status:** done · **FINAL_PLAN:** §2 "Fast commands without AI (open app, simple math)", §7
phase 6 "command palette" · **Architecture:** SPEC-P4.5 (open rules), P1.4 (desktop panels)

## Goal
Ctrl+K anywhere in the app opens a palette. Typing gives instant answers that need no model and no key: arithmetic
(`15% of 2400`, `sqrt(2)*3`), opening an installed app (`open chrome`, or just `chrome`), and jumping to a panel
(`health`). Anything else is one Enter away from the agent.

## Scope change vs STEPS
STEPS lists P6.1 (radial menu) as a dependency. The palette itself lives in the main window and needs nothing from
the overlay; P6.1 adds the global hotkey that also opens it. Nothing here blocks or duplicates P6.1.

## Non-goals
- Learned shortcuts (v1.1), unit/currency conversion, file opening (the Search panel does that).
- Running arbitrary programs or paths: only apps the Start Menu lists.

## Design
- `backend/app/fast/` (self-contained, D-33: standard library only; the host injects the app listing):
  - `math_expr.py`: `evaluate(text) -> MathAnswer(expression, value, display) | None`. `ast` with an allow-list:
    numbers, `+ - * / // % **`, unary ±, parentheses, `pi`, `e`, `sqrt abs round floor ceil log ln log10 sin cos tan
    min max`; `^` → `**`, `×` → `*`, `÷` → `/`, `,` digit grouping removed, `x% of y` and `y + x%`. Limits: 200
    characters, exponent |p| ≤ 1000 and result magnitude ≤ 1e100 (no CPU bombs), no names or calls outside the list.
    Text that is a bare number or has no operator is not math (so `2024` stays a search).
  - `apps.py`: `AppEntry(id, name, path | None, aumid | None)`; `AppCatalog.from_paths(paths, packaged=())` (shortcut
    names without `.lnk` / `.url`, then Store apps `(name, AppUserModelID)` whose id matches
    `<package>_<13-char publisher>!<app>`; uninstallers and help links left out, duplicates merged, a shortcut wins); `match(query, limit=5)`: exact > prefix > word prefix >
    substring, shorter names first. `id` = sha256 of the path or AppUserModelID (first 16 hex): the API never accepts
    a path.
  - `commands.py`: `parse(text, catalog) -> FastResult{math, apps}`: `open <name>` / `launch <name>` / `start
    <name>` search apps only; otherwise math is tried and apps are matched on the whole text (≥ 2 characters).
- Platform: `start_menu_shortcuts() -> list[Path] | Unsupported` (Windows: `.lnk` / `.url` under the common and the
  user's Start Menu `Programs`); `packaged_apps() -> list[(name, aumid)] | Unsupported` (Windows: `Get-StartApps`
  entries whose AppID has `!`, i.e. Store apps such as Notepad, Calculator, Settings; `[]` if PowerShell fails) and
  `open_packaged_app(aumid)` (`explorer.exe shell:AppsFolder\<aumid>`).
- Host glue `app/core/fast_commands.py`: `FastCommands(platform)`: listing takes seconds (PowerShell), so `warm()`
  builds it in the background at app start (desktop lifespan); cached 10 min, and a stale list keeps answering while
  one background refresh runs; `parse(text)`; `open_app(id)` → `open_packaged_app(aumid)` or `open_path(path)`;
  unknown id → `KeyError`.
- API (desktop only, 404 on servers), `routers/fast.py`:
  - `POST /api/v1/fast/parse` `{text}` (1–200 chars) → `{math: {expression, display} | null, apps: [{id, name}]}`.
  - `POST /api/v1/fast/open-app` `{id}` → 204; 404 unknown id, 501 unsupported OS.
  Opening an app the user picked is the user's action (like a click in the Start Menu), not an agent tool: no
  approval prompt. Agents do not get this endpoint as a tool.
- Desktop `features/palette/`: `CommandPalette` dialog (Ctrl+K / Cmd+K toggles, Esc closes, ↑/↓ + Enter), rows: the
  math answer (Enter copies it), apps (Enter opens), panels whose title matches (Enter switches), and "Ask the agent"
  (switches to Chat with the text). `usePaletteResults(text)` debounced 80 ms. `App` gets the palette and an
  `onNavigate` hook; Chat reads a pending prompt.

## Security
Only Start Menu shortcuts and listed Store apps can be opened, by id (a Store app id must match the
AppUserModelID pattern, so nothing else reaches `shell:AppsFolder`). The math evaluator never calls `eval` and rejects names, attributes,
subscripts, comprehensions and lambdas. Input length is capped server-side.

## Tests
Math: operators, precedence, functions, constants, percent forms, `^`, grouping commas, division by zero / bad input
→ None, exponent and size limits, names/attributes/calls outside the list → None, plain numbers not math. Apps:
catalog filtering, ranking, ids stable and path-free, `open` prefix, Store apps added with checked ids (shortcut
wins). Host: cache, background refresh (stale list answers, one refresh), warm-up, open a shortcut or Store app by id,
unknown id. Windows: `Get-StartApps` output parsed, failure → `[]`. API: parse,
open (fake platform), unknown 404, server mode 404. Panel: Ctrl+K opens, math row, Enter opens an app, panel row
switches, "Ask the agent" hands the text to chat.

## Acceptance criteria
- [x] Ctrl+K palette answers math, opens Start Menu apps and switches panels without any model or key.
- [x] Only Start Menu apps can be opened, by id; the math evaluator can't run code or hang.

## Results
- 56 backend tests (`tests/test_fast_commands.py`), 1 api-client test, 5 palette tests; `fast` added to the package
  boundary test (standard library only).
- On the owner's machine: 140 Start Menu apps listed; `chrome` → Google Chrome, `note` → Sticky Notes / OneNote,
  `2*21` → 42. No app was opened during the check.
- Store apps (fixed 2026-12-17, part-by-part testing): Calculator, Notepad, Settings, Photos… have no shortcut file,
  so `open notepad` found nothing. Now listed via `Get-StartApps` (60 on the owner's machine, all ids valid) and
  opened through `shell:AppsFolder`; the 1-4 s listing runs at app start in the background. 60 backend tests.
