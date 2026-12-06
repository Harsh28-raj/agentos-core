# SPEC-P3.5: Extensions page, install / update / uninstall with a permission prompt

**Step:** P3.5 · **Status:** done · **FINAL_PLAN:** §5 "Install" ("read index → show permissions → …") · **Decisions:**
D-47, D-49 · **API:** SPEC-P3.3

## Goal
From the desktop Extensions page the user sees what the registry offers, reviews in plain language what an extension
may do, and installs, updates or uninstalls it.

## Non-goals
Search / categories in the registry list; auto-update of extensions; "allow unverified" (needs a sandbox).

## User flows
1. Page opens → "Available" section → `extensions.registry()` → entries that are not installed or have an update;
   built-ins and up-to-date ones are hidden. Registry unreachable → its reason; installed extensions are unaffected.
2. Install → an inline prompt (form "Install <name>"): version, publisher, the permission list (high risk marked in
   colour and in text for screen readers), a note that the signature shows who published it, not that it is safe.
   Full trust → a checkbox "I understand this extension can do anything I can" must be ticked first. Install →
   `extensions.install(id, approvalFor(entry))` (exact version, permission ids, full-trust flag) → the lists refresh;
   failure → the core's message in an `alert` next to the buttons, prompt stays open.
3. Update → the same prompt ("Update <name> from vX to vY?") → `extensions.update`.
4. Uninstall (user extensions only) → "Remove <name> and its saved secrets?" → Remove / Keep → `extensions.uninstall`.

## Contract
api-client: `PermissionView`, `RegistryEntry`, `RegistryOverview`, `InstallApproval`; `extensions.registry(refresh?)`,
`install(id, approval)`, `update(id, approval)`, `uninstall(id)` (204 via `http.send`). Desktop: `useRegistry()`,
`approvalFor(entry)`, `useInstallExtension()` (install or update), `useUninstallExtension()`; mutations invalidate
`extensionKeys.all` (the registry key is under it). Components: `Available`, `InstallPrompt`, `PermissionList`
(shared with the installed cards).

## Tests
api-client: the four calls, methods, URLs, body. Panel: offers filtered; install only after the prompt with the exact
approval; full trust needs the tick; error shown; update through the prompt; uninstall needs a confirm and built-ins
have none; registry unavailable reason.

## Acceptance criteria
- [x] Nothing installs without the prompt, and the request carries exactly what the prompt showed.
- [x] Full trust needs an explicit extra confirmation.
- [x] Uninstall needs a confirmation; built-ins cannot be uninstalled from the page.

## Results
api-client 13 tests; desktop extensions panel 12 tests (6 new); `pnpm --filter desktop check` green (65 tests).
