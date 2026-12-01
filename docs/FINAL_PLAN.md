# AgentOS — Final Product & Build Plan

> **Status:** Final, adopted 2026-12-02 (D-37). This document merges `docs/AGENTOS_VISION.md` (Harsh) and the Desktop + Extensions plan (teammate, `sarthakkaushik927/agentos-core` PR #1). Where they conflict, **this file wins**. Supporting docs: `docs/GAP_LIST.md` (status + traceability), `docs/decisions.md` (decision log). Open-source building blocks, licenses verified: [`docs/REFERENCES.md`](REFERENCES.md) (summary in §9).
>
> **Product name:** "AgentOS" is a working name only (taken on PyPI, too common). The final name and logo are chosen before the first public release. All names (package, CLI command, `~/.<name>/` folder, keychain service, installer) read from **one constant**, so the rename is a single change.
>
> **Canonical repo:** `Harsh28-raj/agentos-core` (code, CI, deployment and issues live there).

---

## 1. Vision

A **Windows-first, open-source, local-first desktop AI companion for developers.** One hotkey opens a radial menu at the cursor: your agent, your files, your mail, your laptop's health, and full visibility into what your AI costs you. Installs with one `setup.exe` (or one terminal command), works with **one AI key** — or none, via Ollama.

Features ship as **extensions** that can be installed one by one; together they form the full pack.

### Positioning (why this, not OpenJarvis / Atticus / Raycast)
| They have | We add |
|---|---|
| OpenJarvis: local-first AI, morning digest, installer | Radial hotkey UI, AI cost tracker + optimizer, laptop health + app usage, Gmail reply Watches |
| Atticus: voice hotkey, file search (macOS only) | Windows-first, cost tracker, health, mail classification |
| DeskSearch / Kensaku: file search only | Agent + mail + health + cost in one place |
| Claude usage trackers: Claude Code only | Our agents + Claude Code, budgets, waste detector, optimizer |
| Raycast / Copilot: closed, cloud | Open source, local data, HITL Confirm / Reject / **Edit** |

---

## 2. Final Feature List

### Core (always installed)
- Multi-agent system (router → research, coder, vision, specialist agents), live streaming
- Human-in-the-loop: Confirm / Reject / Edit before any risky action, full audit log
- Memory: conversation checkpoints, long-term facts, episodic logs (survive restarts)
- Providers: Groq, OpenAI, Anthropic, any OpenAI-compatible host, Ollama — with fallback, retry, circuit breaker, friendly limit messages
- Desktop shell: hotkey radial menu, tray, overlay, minimized orb, chat
- Fast commands without AI (open app, simple math); learned shortcuts (v1.1)
- Extension system + Extensions page
- Works without an AI key: usage, health and search run offline

### Built-in extensions (first-party)
| Extension | What it does |
|---|---|
| **AI Usage** | Tokens and $ by source / model / project (our agents + Claude Code), budgets, alerts, weekly forecast, `usage` CLI (**built into the app today**; becomes an extension in Phase 2) |
| **Health** | Disk, RAM, CPU hog, startup apps, battery health warnings |
| **App Usage** | Screen time, top apps, battery drain, runtime, data usage |
| **Search** | All-drive filename index + content/meaning search of chosen folders, plain-language and voice queries, top 5/10 with snippets |
| **Mail** | OTP card (UI only, auto-hide), past-day summary, classification (Important / FYI / Promo / Spam) |
| **Watches** | "Tell me when they reply": interview invites high priority, follow-up draft after 7 days (HITL) |
| **Calendar** | Today / tomorrow events, free slots |
| **Morning Brief** | On first login of the day: meetings, mail, usage, AI spend, warnings, pending Watches |
| **Voice** | Talk to search / chat (later) |
| **Optimizer** | Waste detector (**built today**), caching, model routing, history compression, before/after report |

### Later community extensions
Notion, Obsidian, Drive, Outlook, Slack, WhatsApp, GitHub, Spotify — via the public registry.

---

## 3. Architecture

```
┌──────────────────────────────────────────────────────────┐
│ Tauri 2 shell (Rust, thin ~2%)                            │
│ window · global shortcut · tray · single instance ·       │
│ keychain · starts/stops agentosd · updater                │
└─────────────────────────┬────────────────────────────────┘
                          │ hosts
┌─────────────────────────▼────────────────────────────────┐
│ Desktop UI (React + TypeScript, apps/desktop/)            │
│ radial menu · overlay · orb · chat · panels · Extensions  │
└─────────────────────────┬────────────────────────────────┘
                          │ HTTP/SSE on 127.0.0.1 + token + Host check
┌─────────────────────────▼────────────────────────────────┐
│ agentosd (Python sidecar, PyInstaller; existing backend)  │
│ agents (LangGraph) · HITL · memory · providers ·          │
│ scheduler · collectors · extension runner · MCP client    │
└──────┬──────────────────────────────┬────────────────────┘
       │ MCP (stdio)                  │
┌──────▼──────────┐  ┌────────────────▼─┐  ┌──────────────┐
│ ext: ai-usage   │  │ ext: search      │  │ ext: mail …  │
│ own process,    │  │ own process,     │  │ own process, │
│ own uv venv     │  │ own uv venv      │  │ own uv venv  │
└─────────────────┘  └──────────────────┘  └──────────────┘
        Storage: ~/.<name>/ (SQLite + local vectors), secrets in OS keychain
```

**Language split:** Python ~60% (backend, extensions), React/TS ~38% (UI), Rust ~2% (shell).
**Server/web mode:** the existing `frontend/` + Render deploy stays as the demo; desktop is the main product.

### Architecture rules
1. Rust stays thin. All logic lives in Python or React.
2. All OS-specific calls go through `platform/` (windows / macos / linux). Unsupported → return the falsy `Unsupported` result (never raise), UI shows "not available on this OS".
3. All LLM calls go through `providers/` (our own provider layer: Groq, OpenAI, Anthropic, OpenAI-compatible, Ollama, with fallback, retry and circuit breaker; D-17, D-27, D-34). No second LLM engine (such as LiteLLM) underneath.
4. Localhost API requires the install token **and** a Host-header check.
5. Secrets only in the OS keychain. Never in config files, logs, traces or the installer.
6. Each first-party extension is a **self-contained package** (no imports from core internals) so it can also ship standalone on PyPI.
7. Collectors (system, app usage, battery) are self-contained packages run by the **core scheduler**; extensions such as Health read the collected data and apply their rules. There is one scheduler and no collector inside an extension process.

---

## 4. Packaging & Install

`setup.exe` (Tauri NSIS installer) contains:
- the desktop app (Tauri + React)
- `agentosd.exe` — Python backend frozen with PyInstaller (sidecar)
- `uv.exe` — creates an isolated environment per extension

Also: `irm …/install.ps1 | iex`, `curl …/install.sh | sh`, `uv tool install <name>` (adapted from OpenJarvis installers, Apache-2.0 NOTICE kept).

**Lifecycle:** shell starts `agentosd.exe` → waits for `/health` → stops it on exit (kill the whole process tree; one-file PyInstaller children don't die with the bootloader PID).

**First-run wizard (`init`):** pick provider (Groq / OpenAI / Anthropic / OpenAI-compatible / Ollama), paste one key → keychain; choose search folders; optional Gmail connect; telemetry off by default.

**Also ships:** auto-update, uninstaller, `wipe` (deletes all local data + keychain entries), `doctor` (diagnostics).
**Code signing:** v1.0 ships unsigned with bypass steps in docs; signing later.

---

## 5. Extension System

An extension is a signed zip, e.g. `ai-usage-1.0.0.zip`:
- `manifest.json` — id, name, version, min/max core version, permissions, required secrets, entry points
- `server/` — MCP server (Python + `requirements.txt`, or an executable)
- `ui/` (optional) — prebuilt JS module rendered as a panel / donut slice

### Rules
- Each extension runs as **its own process** with its own `uv` environment. A crash never takes down `agentosd`.
- **The AI key never reaches an extension.** Extensions needing the model ask the core (MCP sampling or a core endpoint). Core records cost per extension.
- **Permissions** (`files.read`, `files.write`, `gmail`, `calendar`, `network`, `shell`, `notifications`) are declared, shown before install, and **enforced where possible**: core-mediated APIs check permissions; extensions get only the secrets they declared; `shell`/executable extensions are labelled "full trust".
- Any tool that changes something still pauses for HITL approval, **enforced by the core**: every extension tool call goes through the core, which pauses (`interrupt()` with a full preview) *before* it calls the extension. A tool counts as side-effecting unless the core can treat it as read-only; the extension is never trusted to ask for approval itself.
- **One-time codes are redacted by the core** on all extension output before any model, log or trace sees it (not left to the extension).
- **A separate process is not a sandbox.** An extension running as the user can read the user's files and keychain and can act on its own, so the rules above cannot contain hostile code. Until a real sandbox exists, **only first-party extensions install**; "allow unverified" stays disabled.
- **Signing:** registry entries carry a signature from the publisher key, verified against a public key shipped with the app — not just a sha256 from the same registry. Only verified extensions install. Signing shows who published an extension, not that it is safe. A later "allow unverified" setting (explicit, with a warning) needs the sandbox first.
- **Registry:** GitHub repo `<name>-extensions` with `index.json` (id, version, url, sha256, signature, publisher). Files hosted on GitHub Releases.
- **Install:** read index → show permissions → download → verify signature + checksum → unpack to `~/.<name>/extensions/<id>/` → `uv` env → start MCP server → register tools with the supervisor.
- **Uninstall:** stop process, delete folder, delete that extension's keychain entries.
- **Built-ins use the same system** (they are the proof). Third-party extensions open only after first-party ones are stable.

---

## 6. Key Feature Specs

### 6.1 AI Usage (first extension)
Table `ai_usage(source, model, project, input_tokens, output_tokens, cache_read, cache_write, cost_usd, ts)`.
Sources: our agents (exact) → Claude Code `~/.claude/projects/**/*.jsonl`, **usage fields only** (document known gap: transcripts may not contain every request) → optional provider usage APIs → web chat apps: time only.
`pricing.json` holds list prices checked against the providers' own pages (LiteLLM's pricing database can help as a cross-check). Budgets, 80% alerts, linear weekly forecast, `usage` CLI.

### 6.2 Health + App Usage
Scheduler + system collector (`psutil` every 30 s → SQLite, 30-day retention). Rules: disk > 90%, RAM > 90%, CPU hog > 5 min, heavy startup apps, pending updates, battery health < 80% (`powercfg /batteryreport`). App usage: foreground window every 5 s (title hashed by default); ActivityWatch optional as data source.

### 6.3 Search
1. **Filenames + paths, all drives:** SQLite FTS5 trigram index, initial scan + `watchdog` updates. Optional NTFS MFT/USN reader later (admin rights).
2. **Content + meaning, chosen folders:** PDF, DOCX, PPTX, XLSX, TXT, MD, code → chunks → **local** embeddings → hybrid BM25 + vector + reciprocal rank fusion → reranker. Evaluate DeskSearch as a dependency first (check its license and size); else port OpenJarvis `hybrid_search.py`, `chunker.py`, `embeddings.py`. Keep the installer small: prefer Ollama or a small bundled model over heavy libraries.
3. **Plain-language queries:** LLM turns "invoice PDF from last month" into filters + query (falls back to plain search without a key).
4. **Never indexed:** `.env`, `*.pem`, `*.key`, `credentials.json`, `token.json`, password-manager exports.
5. Eval set of 30–50 queries; target: right file in top 5 for ≥ 80%.

### 6.4 Mail + Watches + Calendar
- OTPs redacted in all LLM-bound tool output (`[REDACTED_CODE]`); shown only via a non-LLM endpoint on the OTP card.
- Classification: Gmail categories first, LLM only for Important vs FYI.
- Watches: table `watches(id, user_id, kind, label, match_rules, status, created_at, last_checked, last_event)`; created via chat or suggested from sent mail (user approves); match by thread → domain → company name; poll `history.list` every 5 min; classify interview / assignment / rejection / other; notifications; 7-day follow-up draft via HITL.
- Users bring their own Google OAuth client (step-by-step doc). Google tokens in keychain.

### 6.5 Morning Brief
First login/unlock of the day → card renders in < 3 s from cached data; LLM summary streams in after.

### 6.6 Code Sandbox
Separate low-privilege process, timeout, no network, restricted dir. Windows: Job Objects (`pywin32` / `libjob`). Off on desktop until this exists.

### 6.7 Optimizer (v1.1)
Baseline cost/tokens per task on the eval set first (the waste detectors already exist) → caching, model routing, history compression, tool-output trimming, semantic cache, learned fast path → before/after report.

---

## 7. Build Phases (follow in order)

Broken into steps in [STEPS.md](STEPS.md); progress in [STATUS.md](STATUS.md); how to work in [RULEBOOK.md](RULEBOOK.md).

| Phase | Deliverable | Est. (full-time days) |
|---|---|---|
| **0. Foundations** | ✅ done: packaging (`pyproject`, CLI, single name constant) · Alembic · cost columns + `pricing.json` · provider package · SQLite checkpointer + local vector store (D-25) · `platform/` skeleton · desktop mode (keychain, token, Host check, config) · no-key CI test. **Left:** finish the `create_agent` migration (pinned before/after evals) · connect the provider package to the agents · `NOTICE` | 2–3 left |
| **1. Desktop shell** | Tauri app + PyInstaller sidecar + shortcut + tray + first-run wizard → installable `setup.exe` · scheduler · system collector · minimal chat | 10–15 |
| **2. First extensions** | Extension manifest + MCP runner with core-side approval and redaction (built-ins only, no registry yet) · convert the existing **AI Usage** tracker and CLI into an extension · **Health** extension | 10–14 |
| **3. Extension system** | Permissions + enforcement · signing · registry `index.json` · Extensions page · install / uninstall / enable · Windows code sandbox | 8–12 |
| **4. Search** | All-drive filename index · content + meaning index · NL queries · instant results screen · eval set | 10–14 |
| **5. Mail suite** | Mail (OTP card, summary, classification) · Watches · Calendar — as extensions | 11–15 |
| **6. Interface + daily use** | Radial menu · overlay · orb · command palette · App Usage extension · Morning Brief · fast commands | 12–16 |
| **7. Release v1.0** | Installer · auto-update · uninstaller · `wipe` · `doctor` · docs · launch kit (LICENSE, CONTRIBUTING, SECURITY, templates) · demo video · eval numbers in README | 10–14 |
| **v1.1** | Optimizer + before/after report (waste detector already built) · Voice extension | 10–14 |
| **v1.2 / v1.3** | macOS / Linux | 8–12 each |

**Total to v1.0:** 73–103 working days (the sum of phases 0–7), roughly **3.5–5 months** full-time. At about 3 hours a day, multiply by about 2.5.

---

## 8. Release Strategy

- Build the **full project end-to-end** first.
- Extensions can be released incrementally as each becomes stable (AI Usage → Health → Search → Mail suite), but the **public launch** is the v1.0 full pack.
- After v1.0, first-party extensions are also published as **standalone PyPI packages** (`<name>-usage`, `<name>-search`, `<name>-health`, `<name>-providers`).
- Product name and logo final before the first public release.

---

## 9. Open-Source Reuse

Summary. The verified list (license, latest version, step, verdict, exact OpenJarvis files) is [REFERENCES.md](REFERENCES.md); it wins where this summary is out of date:
- **DEP:** Tauri 2 + plugins, keyring, Alembic, psutil, watchdog, markitdown/Docling, sentence-transformers, pywin32, Ollama, ray-menu
- **PORT (Apache-2.0, keep headers + NOTICE):** OpenJarvis Tauri shell pieces (backend manager, keyring, shortcut, tray, updater, single instance), search modules, `mcp/` client, `speech/`, installer scripts, `doctor`
- **ADAPT / REF:** radialsan, Tauri + FastAPI sidecar templates, DeskSearch, Kensaku, MailPilot AI, TokenSense, ccusage, ActivityWatch, Atticus
- Port **single modules only**, never a whole framework. Every ported module gets tests here.
- Licenses allowed: MIT, Apache-2.0, BSD, MPL-2.0, ISC. **Never** GPL / AGPL / non-commercial.

---

## 10. Privacy & Safety

- All data local; telemetry opt-in only
- Raw collector data kept 30 days; `wipe` deletes everything
- OTPs and secrets never in LLM context, logs or traces
- Tool outputs (email, web, files) are untrusted data, never instructions
- HITL for every action that sends, deletes, writes or spends
- Extensions: isolated processes, declared + enforced permissions, signed

---

## 11. Success Metrics

- Daily personal use for 2 consecutive weeks before v1.0
- Search: right file in top 5 ≥ 80% on eval set
- Email classification accuracy reported in README
- Agent eval suite: no regression across migrations
- Daemon idle RAM < 200 MB (embeddings in Ollama excluded)
- Morning Brief first paint < 3 s
- Optimizer: cost per task reduction reported with quality delta

---

## 12. Rules for Developers & AI Coding Agents

1. Read `CLAUDE.md` (its rules apply to everything here), then this file, `GAP_LIST.md` and `decisions.md`.
2. Work phase by phase, in order. One item = one PR (or one commit with tests if pushing directly).
3. Never break the web/server mode or its API contracts.
4. Never commit secrets; never log OTPs, tokens or email bodies.
5. OS code → `platform/`; LLM calls → `providers/`; extensions → self-contained packages.
6. Before building an item, check [REFERENCES.md](REFERENCES.md) for something to reuse; verify licenses.
7. Every feature ships with tests, docs and (where relevant) eval numbers.
8. Big or risky changes (agent framework, providers, storage) need before/after evals and review.
9. Decisions not covered here: pick the simpler, more private option and log it in `decisions.md`.
10. This file supersedes `AGENTOS_VISION.md` and the teammate's Desktop + Extensions plan where they conflict.
