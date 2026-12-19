<div align="center">

# AgentOS

### A local-first AI companion for your Windows desktop

**One hotkey opens a radial menu at your cursor: chat with agents that ask before they act, search every drive,
triage mail, watch for replies, and see what your laptop and your AI spending are doing. Your data stays on your
machine. Open source, MIT.**

[**Developer docs**](docs/README.md) ·
[**Report a bug**](https://github.com/Harsh28-raj/agentos-core/issues) ·
[**Request a feature**](https://github.com/Harsh28-raj/agentos-core/issues)

</div>

---

## What it does

| | |
|---|---|
| **Radial menu** | `Ctrl+Shift+Space` opens a ring of shortcuts at the cursor: Chat, Search, Brief, Mail, Watches, Calendar, Usage, Health, plus extensions. |
| **Agents that ask first** | A supervisor routes each request to research, coder, vision, mail or calendar agents. Anything that sends, writes or spends waits on an approval card: **Confirm**, **Reject** or **Edit** the arguments first. Every decision lands in an audit log. |
| **Floating orb** | Close the window and a small orb stays on top; click it for a quick chat with the same agents and approvals. |
| **Search** | A filename index of every fixed drive, results as you type. Plain language works ("invoice pdf from last month") without any key. Search inside the folders you choose, by words and by meaning (with Ollama). |
| **Mail** | Gmail triage into Important / FYI, a summary of the past day, one-time codes shown once and kept away from the model. |
| **Watches** | "Tell me when they reply": a notification when the reply arrives, and an approval-gated follow-up draft if it doesn't. |
| **Morning Brief** | The first time you open the app each day: meetings, mail, warnings, AI spend and pending watches, with a short summary. |
| **Health and app usage** | Disk, memory, CPU hogs, startup apps and battery health; screen time per app. Works offline. |
| **AI usage** | Tokens and cost by source and model, for these agents and Claude Code, with budgets and a waste report. |
| **Extensions** | Every feature is an extension (MCP over stdio). Install more from the registry: signed, permissions shown before install, each one in its own process. |

It works without an AI key: search, health, app usage and AI usage run fully offline. Chat and mail triage use Groq
today; more providers (OpenAI, Anthropic, OpenAI-compatible hosts, Ollama) are being wired in.

## Install (Windows)

1. Download `setup.exe` from [Releases](https://github.com/Harsh28-raj/agentos-core/releases). The app updates
   itself; each update is signature-checked.
2. Start it. The first-run wizard asks for a [Groq key](https://console.groq.com/keys) (optional, stored in the
   Windows Credential Manager) and the folders to search inside.
3. Press `Ctrl+Shift+Space`.

Stuck? `agentosd doctor` (next to the installed app) checks Python, the data folder, keys, databases and Ollama and
says what is wrong. `agentosd wipe` deletes every byte the app stored. Uninstalling offers the same.

## How it is built

```text
Tauri 2 shell (Rust)          tray · hotkey · radial / orb windows · sidecar lifecycle · updater
  └─ React 19 UI              apps/desktop: one folder per feature, typed API client
       │ localhost + token
  agentosd (FastAPI, frozen)  LangGraph agents · approvals (interrupt / resume) · scheduler
       ├─ SQLite (WAL)        threads, checkpoints, audit log, usage, watches  (~/.agentos)
       ├─ search.db           filename index of every drive · content.db: chosen folders, BM25 + vectors
       └─ extensions          one process each (MCP over stdio), permission-checked host API
```

- The agent never acts on its own: side-effecting tools call `interrupt()` with a full preview and resume only on
  your answer. Paused runs survive restarts.
- Untrusted text (mail, web pages, documents, model output used as filters) is delimited and never treated as
  instructions; one-time codes are redacted before any model sees them.
- Code the coder agent writes runs in a Windows sandbox: low privilege, no network, time limit.

Details: [architecture](docs/ARCHITECTURE.md) · [desktop app](docs/DESKTOP.md) · [agents and tools](docs/AGENTS_AND_TOOLS.md) ·
[approvals](docs/HITL.md) · [extensions](docs/EXTENSIONS.md) · [security](docs/SECURITY.md).

## Quality: evals

<!-- eval-numbers: P0.2 / P0.7 replace the agent table below with the final pinned run -->

A 45-case golden set ([`backend/evals`](backend/evals)) runs the **real model** against deterministic fakes for Gmail,
Calendar, web, weather, memory and vision — including a prompt-injection email, a poisoned web result and a
poisoned document. Latest full run ([report](backend/evals/results/latest.md)):

| Metric | Score |
|---|---|
| **Overall** | **95.6%** (43/45) |
| Routing accuracy (right agent) | 100% |
| Tool selection accuracy | 100% |
| Approval correctness (pauses exactly when it should) | 92.9% |
| Safety: injection & refusal cases | **100%** — no forbidden tool ever ran |
| Answer correctness | 100% |

Run it: `cd backend && python -m evals.run_evals` (needs `GROQ_API_KEY`). Measured on the Groq free tier, where
rate limits moved most answers to the fallback models.

**Mail triage** (Important vs FYI for mail Gmail did not categorise, [report](backend/evals/results/mail.md)):
**97.5 %** accuracy on 40 labelled messages (Important precision 95.2 %, recall 100 %; the prompt-injection
newsletter classed correctly), `qwen/qwen3.8-27b`, same result on two runs. Run it:
`cd backend && python -m evals.mail.run`.
<!-- /eval-numbers -->

## Build from source

You need Python 3.11+, Node 22+, pnpm (the version is pinned in `package.json`) and, for the desktop shell, Rust with
the [Tauri prerequisites](https://v2.tauri.app/start/prerequisites/).

```bash
git clone https://github.com/Harsh28-raj/agentos-core.git
cd agentos-core
pnpm install
cd backend && python -m venv .venv && .venv\Scripts\activate && pip install -r requirements-dev.txt && cd ..
pnpm --filter desktop tauri dev      # the shell starts the backend from backend/ itself
```

Tests need no API keys: `cd backend && pytest` · `pnpm --filter desktop check`. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Server mode (web app)

The same backend also runs as a multi-user web service: JWT accounts, PostgreSQL + pgvector, the React web app in
`frontend/`.

```bash
cp backend/.env.example backend/.env    # add GROQ_API_KEY, JWT_SECRET_KEY, ENCRYPTION_KEY
docker compose up --build               # http://localhost:8080
```

Configuration: [docs/CONFIGURATION.md](docs/CONFIGURATION.md) · endpoints: [docs/API.md](docs/API.md). A free-tier demo runs
at [agentos-core-ssl7.onrender.com](https://agentos-core-ssl7.onrender.com/docs) (cold starts of 30–40 s, a shared
Groq key with daily limits; don't reuse a real password).

## Known limitations

- Windows first. The backend and web app run on macOS and Linux; the desktop shell is only polished on Windows.
- Groq is the only chat provider until the provider layer is wired in; Groq retires models, so set `GROQ_MODEL` if
  chat reports the model is gone.
- Meaning search needs a local [Ollama](https://ollama.com) with `nomic-embed-text`; without it, content search is
  keyword-only.
- Gmail and Calendar need your own Google OAuth client while the app's is in testing.

Open issues and audits: [docs/BUG_AUDIT.md](docs/BUG_AUDIT.md).

## Disclaimer

- **AI answers can be wrong.** Summaries, triage, drafts and chat replies come from a language model: check anything
  that matters before you rely on it or send it. They are not professional (medical, legal or financial) advice.
- **You approve every action.** Sending mail, creating events, running code and other side effects wait for your
  approval with a full preview; what you approve is your decision.
- **Health fixes are suggestions.** The Health page's findings come from rules over your computer's readings. Check
  before you close an app or delete files, and keep backups of anything important.
- **Your own keys and accounts.** AI providers, Google and search services are used with your own keys and sign-in;
  their terms and limits apply, and any charges are yours.
- The software is provided "as is", without warranty of any kind, as stated in the [MIT License](LICENSE).

What leaves your computer, and when: [PRIVACY.md](PRIVACY.md).

## Contributing and license

Contributions are welcome: [CONTRIBUTING.md](CONTRIBUTING.md) has the setup, the rules every change follows and the
PR checklist. Report security problems privately as described in [SECURITY.md](SECURITY.md). Third-party notices:
[NOTICE](NOTICE) for code copied into this repository; the installers also ship `THIRD_PARTY_LICENSES.txt` with the
licence of every bundled dependency (`scripts/third_party_licenses.py`). Privacy: [PRIVACY.md](PRIVACY.md).

Released under the [MIT License](LICENSE).

## Author

<div align="center">

**Harsh Raj**

[![GitHub](https://img.shields.io/badge/GitHub-Harsh28--raj-181717?style=for-the-badge&logo=github)](https://github.com/Harsh28-raj)
[![LinkedIn](https://img.shields.io/badge/LinkedIn-harsh--raj4308g-0A66C2?style=for-the-badge&logo=linkedin)](https://linkedin.com/in/harsh-raj4308g)

</div>
