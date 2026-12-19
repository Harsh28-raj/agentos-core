# Privacy

The desktop app is local-first. It has no account, no telemetry, no analytics and no server of ours: we never
receive your data. This page lists what stays on your computer, the few cases where data leaves it, and how to
delete everything.

## What stays on your computer

- **Your data:** chats, approvals, mail triage results, watches, Morning Briefs, search indexes, health and screen-time
  measurements, AI usage records and settings. They live in the app's data folder in your home directory.
- **Your secrets:** AI provider keys and Google sign-in tokens are kept in your operating system's keychain
  (Windows Credential Manager, macOS Keychain, Secret Service on Linux), never in a plain file.
- **Search, health, screen time and AI usage** run fully offline. Meaning search uses a local
  [Ollama](https://ollama.com) if you have one.

## When data leaves your computer

Only when you use the feature, and only to the service that feature needs:

| Feature | Sent to | What is sent |
|---|---|---|
| Chat, mail triage, summaries | The AI provider you set up (currently Groq), with **your own key** | The messages and the context the agent needs for that request. The provider's own privacy policy and terms apply. |
| Gmail and Calendar | Google, after you sign in | Requests to read your mail and calendar, create drafts and add events. Access is limited to the permissions shown when you connect: reading mail, writing drafts, calendar events and free/busy. Anything that writes asks for your approval first. |
| Web search (if you add a Tavily key) | Tavily | The search query. |
| Weather | wttr.in | The place you asked about. |
| Updates | GitHub | A check for a newer version, which reveals your IP address and app version, as any download does. |
| Extension registry | GitHub | A download of the list of available extensions. |
| Extensions you install | Whatever that extension declares | Each extension shows its permissions before you install it and runs in its own process. Its author's privacy terms apply to what it sends. |

Google data is used only to provide these features to you. It is not sold, shared, or used to train models by us.

## Deleting your data

- **Disconnect Google** in Settings to revoke the app's access, or remove it from your Google Account's security page.
- **Remove a key** in Settings to delete it from the keychain.
- **Delete everything:** run the app's `wipe` command (see [docs/DESKTOP.md](docs/DESKTOP.md)), or tick "Delete the
  application data" when you uninstall. It removes the data folder, the app's browser data and every keychain entry
  the app created.

## Server mode

If you, or someone else, host the web version (server mode), your data is stored on that server, and whoever runs
it is responsible for it. This page covers the desktop app only.

## Changes and contact

Changes to this page are recorded in the repository's history. For a privacy question, open an issue. For a security
problem, report it privately as described in [SECURITY.md](SECURITY.md).
