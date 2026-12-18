# Specs

One spec per step in [../STEPS.md](../STEPS.md), named `SPEC-<step>-<slug>.md` (e.g. `SPEC-P1.3-sidecar.md`).
`SPEC-000` is the cross-cutting desktop architecture every step follows. The chain a spec starts is in
[../RULEBOOK.md](../RULEBOOK.md) §1: **spec → contract → tests → implementation → checks → docs → status → commit**.

Keep specs short (one to three screens). Write *decisions and contracts*, not prose. A spec is updated, never
silently contradicted: if the code must differ, change the spec in the same commit.

| Spec | Step | Status |
|---|---|---|
| [SPEC-000-desktop-architecture.md](SPEC-000-desktop-architecture.md) | all | adopted |
| [SPEC-P0.3-sqlite-tuning.md](SPEC-P0.3-sqlite-tuning.md) | P0.3 | done |
| [SPEC-P1.1-desktop-scaffold.md](SPEC-P1.1-desktop-scaffold.md) | P1.1 | done |
| [SPEC-P1.2-shared-client.md](SPEC-P1.2-shared-client.md) | P1.2 / P1.2b | a done, b todo |
| [SPEC-P1.3-sidecar.md](SPEC-P1.3-sidecar.md) | P1.3 | done |
| [SPEC-P1.4-sidecar-freeze.md](SPEC-P1.4-sidecar-freeze.md) | P1.4 | done |
| [SPEC-P1.5-desktop-controls.md](SPEC-P1.5-desktop-controls.md) | P1.5 | adopted |
| [SPEC-P1.6-settings.md](SPEC-P1.6-settings.md) | P1.6 | done |
| [SPEC-P1.7-desktop-chat.md](SPEC-P1.7-desktop-chat.md) | P1.7 | done |
| [SPEC-P1.9-windows-installer.md](SPEC-P1.9-windows-installer.md) | P1.9 | draft |
| [SPEC-P1.10-visual-identity.md](SPEC-P1.10-visual-identity.md) | P1.10 | done |
| [SPEC-P1.10d-glass-destinations.md](SPEC-P1.10d-glass-destinations.md) | P1.10d | adopted |
| [SPEC-P1.10b-glass-startup.md](SPEC-P1.10b-glass-startup.md) | P1.10b | done |
| [SPEC-P1.10c-cinematic-dashboard.md](SPEC-P1.10c-cinematic-dashboard.md) | P1.10c | done |
| [SPEC-P2.1-extension-manifest.md](SPEC-P2.1-extension-manifest.md) | P2.1 | done |
| [SPEC-P1.8-scheduler-collector.md](SPEC-P1.8-scheduler-collector.md) | P1.8 | done |
| [SPEC-P4.1b-search-live-updates.md](SPEC-P4.1b-search-live-updates.md) | P4.1b | done |
| [SPEC-P4.2-content-extraction.md](SPEC-P4.2-content-extraction.md) | P4.2 | done |
| [SPEC-P4.1c-search-cleanup.md](SPEC-P4.1c-search-cleanup.md) | P4.1c | done |
| [SPEC-P2.2-mcp-runner.md](SPEC-P2.2-mcp-runner.md) | P2.2 | done |
| [SPEC-P2.3-extension-gateway.md](SPEC-P2.3-extension-gateway.md) | P2.3 | done |
| [SPEC-P3.3-extension-registry.md](SPEC-P3.3-extension-registry.md) | P3.3 | done |
| [SPEC-P3.5-extensions-install-ui.md](SPEC-P3.5-extensions-install-ui.md) | P3.5 | done |
| [SPEC-P3.4-windows-code-sandbox.md](SPEC-P3.4-windows-code-sandbox.md) | P3.4 | done |
| [SPEC-P7.2b-uninstall-wipe.md](SPEC-P7.2b-uninstall-wipe.md) | P7.2b | done (by-hand check: owner) |
| [SPEC-P7.4-launch.md](SPEC-P7.4-launch.md) | P7.4a / P7.4b | P7.4a done; P7.4b waits for the owner |
| [SPEC-P7.1-auto-update.md](SPEC-P7.1-auto-update.md) | P7.1 | done (key + by-hand update: owner) |
| [SPEC-P4.1-filename-index.md](SPEC-P4.1-filename-index.md) | P4.1 | done |
| [SPEC-P5.2a-mail-digest-otp.md](SPEC-P5.2a-mail-digest-otp.md) | P5.2a | done |
| [SPEC-P5.2b-mail-triage-summary.md](SPEC-P5.2b-mail-triage-summary.md) | P5.2b | done |
| [SPEC-P5.3-watches.md](SPEC-P5.3-watches.md) | P5.3 | done |
| [SPEC-P6.5-morning-brief.md](SPEC-P6.5-morning-brief.md) | P6.5 | done |
| [SPEC-P6.1-radial-menu.md](SPEC-P6.1-radial-menu.md) | P6.1 | done (by-hand check: owner) |
| [SPEC-P6.2-orb-overlay.md](SPEC-P6.2-orb-overlay.md) | P6.2 | done (by-hand check: owner) |
| [SPEC-P4.4-plain-language-search.md](SPEC-P4.4-plain-language-search.md) | P4.4 | done |

## Template

```markdown
# SPEC-<step>: <title>

**Step:** <id> · **Status:** draft | adopted | done · **FINAL_PLAN:** §<n> · **Decisions:** D-<n>

## Goal
One or two sentences: what the user can do after this step that they couldn't before.

## Non-goals
What this step deliberately does not do (and which step does it).

## User flows (end to end)
1. Actor does X → UI shows Y → API call Z → stored in W → UI shows result.
   Include the failure path of each flow (offline backend, no key, denied permission, …).

## CRUD matrix
| Entity | Create | Read | Update | Delete | Who / scope |
|---|---|---|---|---|---|

## Contract
- HTTP: `METHOD /api/v1/path` → request model, response model, status codes (401, 404, 409, 422, 503).
- IPC (Tauri commands/events), CLI flags, file formats, MCP tools: exact names and shapes.

## Data model
Tables / files / keychain entries, indexes, retention, which SQLite file. Migration needed? (one at a time)

## Design
Modules and their single responsibility, interfaces (Protocols), what is injected, what is reused from existing
code or ported from OpenJarvis (path + license).

## Concurrency, caching, performance
What runs async / in threads / in processes, bounds, caches and their invalidation, budgets (latency, RAM, size).

## Security and privacy
Identity (`get_current_user`), scoping by `user.id`, secrets, HITL (`interrupt()` before side effects), redaction,
untrusted input.

## Tests
Bullet list; each acceptance criterion maps to at least one.

## Acceptance criteria
- [ ] …
```
