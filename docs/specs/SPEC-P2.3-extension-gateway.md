# SPEC-P2.3: Extension tool gateway

**Step:** P2.3 · **Status:** done · **FINAL_PLAN:** §5 · **Builds on:** SPEC-P2.2 · **Decision:** D-45

## Goal and scope
Every extension tool call goes through the core, which decides on approval, filters the output and records the call
per extension. The extensions run inside the app (desktop mode) and the agents can use their tools.
Non-goals: permission enforcement and secrets from the keychain (P3.1), signatures (P3.2), MCP sampling (extensions
using the model), the Extensions page and its endpoints (P2.6), bundling built-ins and `uv` in the installer (P2.4/P1.9).

## Contract
`Gateway(supervisor, lookup, ledger=, approval=interrupt).call(extension_id, tool, arguments)` (async) →
`GatewayOutcome(approved, result)`.
- The extension must be known and running with that tool; ids are validated; arguments must be a bounded JSON object
  (32 KB, depth 20, ≤ 10,000 nodes, finite numbers). Violations raise `GatewayError` **before** any approval.
- `needs_approval(ext, tool)` is false only for a **built-in**, not-full-trust extension's declared
  `read_only_tools` (D-45). Otherwise `interrupt()` with the preview `{message, tool: "extension_tool", action,
  extension, extension_id, extension_tool, tool_description, arguments_json}`; `arguments_json` is the exact
  serialized call (never a nested object the card would show as `[object Object]`).
- Reject → `GatewayOutcome(False, None)`, extension never called. Edit → only `arguments_json`, parsed and re-validated;
  any other key, invalid JSON, non-object or `NaN` fails closed (`GatewayError`).
- The supervisor gets exactly the approved arguments. Any exception → `GatewayError("The extension tool <tool> could
  not be run.")`, never details. Result → `filter_result` (below).
- Every call is recorded in `UsageLedger` (outcome ok / tool_error / failed / denied, approved flag, time spent).

**Output filter** (`output_filter.py`): text blocks and structured keys/values go through `app.ai.redaction`; code
wording anywhere in the result (or a sibling key/value) is context for every string; non-text blocks and binary-looking
keys (`data`, `base64`, `blob`, `image`, `audio`) are omitted; 200,000 characters, 1,000 blocks, depth 20, 10,000 nodes.
Pattern-based: not a guarantee against encoded or unrecognised secrets.

**Host** (`host.py`) and **agent** (`app/ai/agents/extensions_agent.py`): `open_extension_host(roots)` discovers,
starts all in a background task and stops all on exit. With `EXTENSIONS_ENABLED` (desktop mode only; always off in
server mode) the lifespan opens it and `build_supervisor_graph(extensions=host)` adds `extensions_agent` with
`list_extension_tools` and `call_extension_tool`. Two fixed tools because extensions start after the graph is built and
can stop or restart. Output reaches the model marked as data and truncated to 8,000 characters. Without a host the
router prompt is byte-identical to the evaluated one.

## Security and behavior
- Approval happens before any supervisor call; a graph resume re-runs only validation and preview construction.
  Approvals are never cached or inferred.
- Errors and logs never contain arguments, results or extension output. Ids in messages are validated identifiers.
- The extension still never sees the AI key (P2.2 env allow-list). Secrets: none are handed out until P3.1.
- Extension descriptions and output are untrusted: the agent prompt says output is data, not instructions.

## Tests and acceptance
- [x] Preview contains the exact identity, description and complete serialized arguments; confirm / reject / edit
  (`tests/test_extension_gateway.py`, 28 tests).
- [x] Approval policy: only built-in + not full trust + declared read-only skips it; user extension claims, shell
  permission and executables all ask.
- [x] Unknown extension/tool, invalid JSON, oversized or deep input, bad edits and missing graph context fail closed.
- [x] Text, nested structured strings and contextual codes are redacted; binary content and excessive output omitted.
- [x] Accounting per extension; extension failures reported without details.
- [x] Real LangGraph pause/resume (gateway alone) and the full chat API flow: `/chat` pauses with the preview and no
  call, `/chat/approve` runs it once, the model never sees the OTP (`tests/test_extensions_agent.py`).
- [x] Host: discovery → background start → running tools → stop on exit; nothing installed → nothing started.
- [x] Approval card: identity read-only, `arguments_json` in a text area, edit sends only it (`packages/chat-ui`).
- [x] Full backend suite, ruff, chat-ui check green.
