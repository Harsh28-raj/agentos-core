# Human-in-the-Loop (approvals)

Side-effecting tools — `send_email`, `create_calendar_event`, `remember_fact` and (when enabled)
`python_code_interpreter` — never act without explicit human approval of a preview that matches exactly what will happen.

## Mechanism

```python
# inside the tool (gmail.py / calendar_tools.py)
approved, edits = resolve_approval(interrupt({
    "message": "...", "tool": "send_email", "action": "send_email",
    "recipient": ..., "subject": ..., "body": ..., "draft_id": ...,
}))
if not approved:
    return "Email sending was cancelled by the user."
# apply edits, then perform the side effect
```

1. `interrupt(payload)` stops the graph; the checkpointer stores the paused state (Postgres → survives restarts).
2. The API detects it with `pending_interrupts(graph, cfg)` (walks `aget_state(cfg, subgraphs=True)`).
3. The client gets `hitl_interrupt: true` + `interrupt_data` (= payload) or an SSE `hitl_pause` event.
4. The user answers; the API resumes with `Command(resume=value)`. LangGraph **re-runs the tool from the top**
   and `interrupt()` now returns `value`. Therefore everything before `interrupt()` must be read-only
   (e.g. `send_email` re-reads the draft for the preview — harmless).
5. If several tools paused in parallel, **every** pending action is returned (`interrupts: [{id, data}]`), shown in
   the ApprovalCard, and answered in one resume (`{interrupt_id: value}`), so none is left half-resumed.

### Concurrency
Only one run per thread at a time (`thread_guard` in `routers/chat.py`). A second request for a thread that is
still running gets **409** instead of queueing — otherwise a double click, a second tab or a retry would resume
the same approval twice and execute the side effect twice. Runs are detached from the HTTP connection
(`run_detached` / a producer task for SSE), so closing the tab cannot stop a run between "tool acted" and
"result checkpointed". The lock is per process: run one worker process.

## Resume values (`resolve_approval`)

| Value | Meaning |
|---|---|
| `"CONFIRM"` | approve as shown |
| `"REJECT"` (or any other string) | cancel; the tool returns a cancellation message and the agent tells the user |
| `{"decision": "EDIT", "args": {...}}` | approve with changed fields (only keys present are changed) |

`send_email` + edit of `recipient`/`subject`/`body` sends a **new message** with the edited content instead of the stale draft.
`send_email(draft_id, recipient=…)` where the model's recipient/subject/body differ from the stored draft previews the
merged content with `draft_id: null` and sends exactly that as a new message — the draft is only sent as-is when it
matches the preview. Edits that blank a required field (recipient/subject/body, event title/times) are refused.

## Three ways to answer

| Channel | How |
|---|---|
| Buttons (UI `ApprovalCard`) | `POST /api/v1/chat/approve {thread_id, action, updated_args?, interrupt_id?, interrupt_ids?}` |
| Chat text, non-streaming | `POST /api/v1/chat {message: "yes"}` |
| Chat text, streaming | `POST /api/v1/chat/stream {message: "no"}` |

With several pending actions: CONFIRM / REJECT (and chat "yes" / "no") apply to all of them; EDIT changes only the
action named by `interrupt_id` (required, `400` otherwise) and confirms the others. `interrupt_ids` is the set the
user was shown — if it no longer matches the pending set the server answers `409` and the UI reloads.

### Chat text parsing — `classify_approval()` in `app/core/hitl.py`

Whole-word matching, in this order:
0. Fixed approving idioms that contain a negative word are removed first: `no problem`, `no worries`, `why not`,
   `not a big deal`, `don't wait`, … ("yes, no problem" → CONFIRM; "no, no problem" still → REJECT).
1. Any **negative** word (`no, not, don't, never, cancel, reject, stop, abort, deny, nahi, mat, …`) → `REJECT`.
2. Any **hesitant** word (`maybe, wait, later, edit, change, but, ?, shayad, …`) → `None` (re-ask).
3. Any **affirmative** word/phrase (`yes, confirm, approve, ok, sure, haan, go ahead, do it, send it, bhej do, …`) → `CONFIRM`.
4. Otherwise → `None` (re-ask; the action stays paused, state is untouched).

Examples: "no, don't do it" → REJECT · "eyes on it later" → re-ask · "yes but change the subject" → re-ask · "ok bhej do" → CONFIRM.

## Extension tools (P2.3)

`call_extension_tool` pauses through the extension gateway with `tool: "extension_tool"` and the fields `extension`,
`extension_id`, `extension_tool`, `tool_description`, `arguments_json` (the exact JSON that will be sent). Only
`arguments_json` can be edited (`{"decision": "EDIT", "args": {"arguments_json": "..."}}`); it is re-validated, and any
other edited key fails closed. The approval card shows the identity fields read-only and the JSON in a text area.

Watches (SPEC-P5.3) use this path: `watch_create`, `watch_stop` and `watch_followup_draft` pause with their exact
JSON (`{watch_id, to, subject, body}` for the follow-up draft). Only while the approved call runs may the extension
write through the host API (D-52), so a rejected or edited call can never write something else.

## Invariants (do not break)

- **Never call `update_state` / `aupdate_state` while a thread is paused** — it discards the pending interrupt
  (verified). Answer only with `Command(resume=...)`.
- Never trim stored history with `RemoveMessage`; trim only the model's view (`context_window`).
- Every decision is audited, one row **per action**: `episodic_logs` row with `tool_name=HITL_<DECISION>`, `action_taken`,
  `original_args` (the payload), `modified_args`, `human_feedback`, keyed by the user-scoped thread key.
- A paused tool's `tool_start` is logged as `awaiting_approval`; the resumed run logs its own start/end.
- Approvals are per user: another user can neither see nor resume the thread (`409`).

## Tested in `tests/test_api.py`

`test_negative_reply_rejects_and_never_calls_google`, `test_ambiguous_reply_keeps_waiting`,
`test_yes_in_chat_confirms`, `test_approve_endpoint_confirm_returns_reply_and_audits`,
`test_approve_endpoint_edit_changes_args`, `test_approve_endpoint_reject`,
`test_stream_resumes_pending_approval`, `test_users_cannot_see_or_approve_each_other`;
`tests/test_fixes.py`: `test_50_*` (concurrency), `test_51_*` (several pending actions), `test_52_*` (email preview),
`test_54_*` (code interpreter), `test_63_*` (remember_fact), `test_66_*` (idioms).
