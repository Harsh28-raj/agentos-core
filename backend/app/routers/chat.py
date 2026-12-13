"""Chat, streaming, approval (human-in-the-loop) and history endpoints.

Every endpoint is authenticated. The LangGraph thread key is always built from the
authenticated user id, so one user can never read, resume or delete another user's thread.

Concurrency: one run per thread at a time. A second request for a thread that is still
running gets 409, so a double click, a second tab or a retry can never resume the same
approval twice (which would execute the side effect twice). Runs are detached from the HTTP
connection: if the browser goes away mid-run, the run still finishes and is checkpointed.
The lock is per process - run a single worker process (see docs/DEPLOYMENT.md).
"""
import asyncio
import json
import logging
import re
import time
import weakref
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langgraph.types import Command
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from app.ai.agents.supervisor import ALL_MEMBERS
from app.core import brand, config
from app.core.deps import CurrentUser, get_current_user
from app.core.hitl import classify_approval
from app.core.pricing import call_cost, usage_parts
from app.core.ratelimit import count_message, limit_chat, record_turn
from app.db.models import ChatThread, EpisodicLog, _utcnow
from app.db.postgres import AsyncSessionLocal, log_episodic_event

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["Chat"])

THREAD_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
# The names POST /upload gives stored images (uuid4 hex + extension)
STORED_FILE_PATTERN = r"^[0-9a-f]{32}\.(png|jpg|jpeg|webp)$"
MAX_ATTACHMENTS = 5
_background_tasks: set[asyncio.Task] = set()
# Locks are dropped automatically once no request holds them
_thread_locks: "weakref.WeakValueDictionary[str, asyncio.Lock]" = weakref.WeakValueDictionary()

BUSY_DETAIL = "This conversation is still working on a previous request. Wait for it to finish."
STALE_DETAIL = "The actions waiting for approval have changed. Reload the conversation and review them again."


class Attachment(BaseModel):
    """A file uploaded just before this message (POST /upload). Images carry their stored name."""
    name: str = Field(min_length=1, max_length=255)
    stored_file: str | None = Field(None, pattern=STORED_FILE_PATTERN)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    thread_id: str = Field("default", pattern=THREAD_ID_PATTERN)
    attachments: list[Attachment] = Field(default_factory=list, max_length=MAX_ATTACHMENTS)


class ApproveRequest(BaseModel):
    thread_id: str = Field("default", pattern=THREAD_ID_PATTERN)
    action: Literal["CONFIRM", "REJECT", "EDIT"]
    updated_args: dict[str, Any] | None = None
    # Which pending action `updated_args` applies to. Required for EDIT when several are pending.
    interrupt_id: str | None = Field(None, max_length=128)
    # The pending actions the user was shown. If given and no longer current -> 409.
    interrupt_ids: list[str] | None = Field(None, max_length=50)
    feedback_message: str | None = Field(None, max_length=2000)


# ---------------------------------------------------------------- helpers

class RenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=80)


def thread_title(message: str) -> str:
    """Sidebar title from the first message: first line, collapsed whitespace, at most 60 chars."""
    first = re.sub(r"\s+", " ", (message or "").strip().splitlines()[0] if message and message.strip() else "")
    return (first[:57].rstrip() + "…") if len(first) > 60 else (first or "New conversation")


async def touch_thread(user: CurrentUser, thread_id: str, first_message: str | None = None) -> None:
    """Creates the sidebar entry on the first message of a thread, then bumps its updated_at.
    Never blocks a chat turn: a failure here only affects the history list."""
    if not AsyncSessionLocal:
        return
    try:
        async with AsyncSessionLocal() as session:
            row = (await session.execute(
                select(ChatThread).where(ChatThread.user_id == user.id, ChatThread.thread_id == thread_id)
            )).scalars().first()
            if row:
                row.updated_at = _utcnow()
            else:
                session.add(ChatThread(user_id=user.id, thread_id=thread_id, title=thread_title(first_message or "")))
            await session.commit()
    except Exception as e:
        logger.warning(f"Could not update the thread list: {e}")


def session_key(user: CurrentUser, thread_id: str) -> str:
    return f"agentos_new:{user.id}_{thread_id}"  # stored key prefix: never derived from brand.py (D-31)


def graph_config(user: CurrentUser, thread_id: str) -> dict:
    return {
        "configurable": {"thread_id": session_key(user, thread_id), "user_id": user.id},
        "recursion_limit": config.RECURSION_LIMIT,
        # Shown on every trace in LangSmith (when enabled) so runs can be filtered by user/thread
        "run_name": f"{brand.NAME}-turn",
        "tags": [brand.NAME],
        "metadata": {"user_id": user.id, "thread_id": thread_id},
    }


def _key_parts(key: str) -> tuple[str, str]:
    """agentos_new:<user_id>_<thread_id> -> (user_id, thread_id). User ids are numeric."""
    user_id, _, thread_id = key.split(":", 1)[-1].partition("_")
    return user_id, thread_id


def get_graph(request: Request):
    graph = getattr(request.app.state, "graph", None)
    if graph is None:
        detail = ("The AI model is not configured: set GROQ_API_KEY in the backend environment and restart it."
                  if not config.GROQ_API_KEY else
                  "The agent engine failed to start. Check the backend logs.")
        raise HTTPException(status_code=503, detail=detail)
    return graph


class ThreadBusy(Exception):
    pass


def thread_busy(key: str) -> bool:
    lock = _thread_locks.get(key)
    return lock is not None and lock.locked()


@asynccontextmanager
async def thread_guard(key: str):
    """Exclusive access to one thread. Raises ThreadBusy instead of queueing behind a running
    request: a queued duplicate approval would otherwise run as soon as the first finished."""
    lock = _thread_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _thread_locks[key] = lock
    if lock.locked():
        raise ThreadBusy(key)
    async with lock:  # no await between the check and the acquire: atomic in asyncio
        yield


async def run_detached(coro):
    """Runs `coro` in its own task so a client disconnect cannot cancel a run half-way
    (e.g. after a tool acted but before its result was checkpointed)."""
    task = asyncio.create_task(coro)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return await asyncio.shield(task)


async def pending_interrupts(graph, cfg: dict) -> list:
    """All interrupt() calls waiting for a human, including ones inside subgraphs."""
    state = await graph.aget_state(cfg, subgraphs=True)
    found = {}
    for item in getattr(state, "interrupts", ()) or ():
        found[item.id] = item
    for task in state.tasks:
        for item in task.interrupts:
            found[item.id] = item
    return list(found.values())


def _data(item) -> dict:
    return item.value if isinstance(item.value, dict) else {}


def resume_command(interrupts: list, decide) -> Command:
    """`decide(interrupt_id)` returns the resume value for one pending action. Every pending
    action is answered in the same resume, so none is left half-resumed."""
    if len(interrupts) <= 1:
        return Command(resume=decide(interrupts[0].id if interrupts else None))
    return Command(resume={item.id: decide(item.id) for item in interrupts})


def pause_payload(interrupts: list, reply: str | None = None) -> dict:
    actions = [{"id": item.id, "data": _data(item)} for item in interrupts]
    if not reply:
        names = ", ".join(a["data"].get("action", "action") for a in actions)
        reply = (f"⏸️ Awaiting your approval before executing: {names}" if len(actions) <= 1 else
                 f"⏸️ {len(actions)} actions are waiting for your approval: {names}. Review all of them below.")
    return {
        "reply": reply,
        "hitl_interrupt": True,
        "interrupt_data": actions[0]["data"] if actions else {},  # first action (backwards compatible)
        "interrupts": actions,  # every pending action, each with its id
        "pending_count": len(actions),
    }


def final_reply(messages: list[BaseMessage]) -> str:
    """Last assistant text produced after the latest user message."""
    last_human = max((i for i, m in enumerate(messages) if isinstance(m, HumanMessage)), default=-1)
    for message in reversed(messages[last_human + 1:]):
        if isinstance(message, AIMessage) and message.content and not message.tool_calls:
            return str(message.content)
    return "I couldn't produce an answer for that. Could you rephrase?"


def friendly_error(error: Exception) -> str:
    text = str(error)
    if "Rate limit reached" in text or "rate_limit_exceeded" in text:
        return "⚠️ Groq rate limit reached for this model. Please wait a moment and try again."
    if "tool call validation failed" in text or "tool_use_failed" in text:
        return "I got a bit confused while trying to use my tools. Could you please rephrase your request?"
    if "recursion" in text.lower():
        return "I tried to process your request but needed too many steps. Could you be more specific?"
    name = type(error).__name__
    if "model_not_found" in text or "does not exist or you do not have access" in text:
        return ("⚠️ The configured AI model is not available on this Groq account. "
                "Set GROQ_MODEL / GROQ_VISION_MODEL to a current model (see console.groq.com/docs/models).")
    if name == "AuthenticationError" or "invalid_api_key" in text or "Invalid API Key" in text:
        return "⚠️ The AI provider rejected the API key. Check GROQ_API_KEY on the server."
    if name in {"APIConnectionError", "APITimeoutError"} or "Connection error" in text:
        return "⚠️ Could not reach the AI provider. Check the server's internet connection and try again."
    return "⚠️ Something went wrong while processing your request. Please try again."


async def audit_decisions(user, thread_id, interrupts, decide, feedback=None):
    """One audit row per answered action, with that action's own decision and arguments."""
    for item in interrupts:
        value = decide(item.id)
        decision = value["decision"] if isinstance(value, dict) else value
        await log_episodic_event(
            thread_id=session_key(user, thread_id),
            run_id=item.id,
            tool_name=f"HITL_{decision}",
            action_taken=decision,
            original_args=_data(item) or None,
            modified_args=value.get("args") if isinstance(value, dict) else None,
            human_feedback=feedback,
            status="completed",
        )


def _spawn(coro):
    task = asyncio.create_task(coro)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


def _log_in_background(**kwargs):
    _spawn(log_episodic_event(**kwargs))


# Tool results that report a failure (tools return errors as text, never raise)
_FAILED_RE = re.compile(r"^\s*(error\b|[\w ]{0,40}\berror:|failed\b|.*\bwas cancelled by the user)", re.IGNORECASE)


def tool_failed(output: str) -> bool:
    return bool(_FAILED_RE.match(output or ""))


class TokenGate:
    """Filters one model run's streamed text. Small models sometimes print a tool call as
    JSON/XML text, which the fallback parser turns into a real call only after the model has
    finished, so those tokens must never reach the user. Text from the first `{`/`<` is held
    while it could still be such a payload; it is released if it turns out not to be one and
    dropped (for the rest of the run) if it is. The final `done` reply is always complete."""

    PREFIXES = ('{"name"', '{"type"', '{"function"', '{"tool', "<function", "<tool")

    def __init__(self):
        self.pending = ""
        self.blocked = False

    def feed(self, text: str) -> str:
        if self.blocked:
            return ""
        self.pending += text
        out = ""
        while self.pending:
            starts = [i for i in (self.pending.find("{"), self.pending.find("<")) if i >= 0]
            if not starts:
                out, self.pending = out + self.pending, ""
                break
            idx = min(starts)
            out, self.pending = out + self.pending[:idx], self.pending[idx:]
            compact = re.sub(r"\s+", "", self.pending).lower()
            if any(compact.startswith(p) for p in self.PREFIXES):
                self.blocked, self.pending = True, ""
                break
            if any(p.startswith(compact) for p in self.PREFIXES):
                break  # could still become a tool payload: wait for more text
            out, self.pending = out + self.pending[0], self.pending[1:]
        return out

    def finish(self) -> str:
        text, self.pending = ("" if self.blocked else self.pending), ""
        return text


# Tokens from these nodes are internal: routing JSON, and models called inside tools (vision)
_SILENT_NODES = {"supervisor", "tools"}


async def iter_events(graph, cfg: dict, graph_input, key: str):
    """Runs the graph once and yields UI events. Tool calls are written to the audit log here,
    so /chat, /chat/approve and /chat/stream all leave the same trail. The final event is
    either {"type": "hitl_pause", ...} or {"type": "done", ...}."""
    input_tokens = output_tokens = cache_read = cache_write = 0
    cost: float | None = 0.0  # becomes None as soon as one call's model has no price
    started_at, tools_used = time.monotonic(), 0
    last_route = None
    open_tools: dict[str, str] = {}  # run_id -> tool name, for tools that started but did not finish
    gates: dict[str, TokenGate] = {}
    models: list[str] = []  # models that actually answered (shows when a fallback took over)
    async for event in graph.astream_events(graph_input, config=cfg, version="v2"):
        kind = event.get("event")
        name = event.get("name", "")
        node = event.get("metadata", {}).get("langgraph_node")
        run_id = str(event.get("run_id"))
        if kind == "on_chain_start" and name in ALL_MEMBERS and node == name and name != last_route:
            last_route = name
            yield {"type": "route", "agent": name, "content": f"Routing task to {name.replace('_', ' ').title()}"}
        elif kind == "on_chain_start" and name == "supervisor" and node == name:
            last_route = None
        elif kind == "on_tool_start":
            tools_used += 1
            tool_input = event.get("data", {}).get("input", {})
            open_tools[run_id] = name
            _log_in_background(thread_id=key, run_id=event.get("run_id", "unknown"), status="started",
                               tool_name=name, tool_input=tool_input)
            yield {"type": "tool_start", "tool": name, "content": f"Executing tool: {name}", "input": tool_input}
        elif kind == "on_tool_end":
            output = str(getattr(event.get("data", {}).get("output", ""), "content", event.get("data", {}).get("output", "")))
            open_tools.pop(run_id, None)
            status = "failed" if tool_failed(output) else "completed"
            _log_in_background(thread_id=key, run_id=event.get("run_id", "unknown"), status=status,
                               tool_name=name, tool_output={"output": output[:5000]})
            yield {"type": "tool_end", "tool": name, "content": f"Finished executing {name}", "output": output[:150],
                   "status": status}
        elif kind == "on_chat_model_end":
            model_name = event.get("metadata", {}).get("ls_model_name")
            if model_name and model_name not in models:
                models.append(model_name)
                if model_name != config.GROQ_MODEL and model_name != config.GROQ_VISION_MODEL:
                    logger.warning(f"Fallback model answered: {model_name} (primary {config.GROQ_MODEL})")
            usage = getattr(event.get("data", {}).get("output"), "usage_metadata", None) or {}
            call_in, call_out, call_read, call_write = usage_parts(usage)
            input_tokens += call_in
            output_tokens += call_out
            cache_read += call_read
            cache_write += call_write
            if usage and cost is not None:
                call = call_cost(model_name, call_in, call_out, call_read, call_write)
                cost = None if call is None else cost + call
            gate = gates.pop(run_id, None)
            if gate and (rest := gate.finish()):
                yield {"type": "token", "content": rest}
        elif kind == "on_chat_model_stream" and node not in _SILENT_NODES:
            chunk = event.get("data", {}).get("chunk")
            content = getattr(chunk, "content", None) if chunk is not None else None
            if content and isinstance(content, str) and not getattr(chunk, "tool_call_chunks", None):
                text = gates.setdefault(run_id, TokenGate()).feed(content)
                if text:
                    yield {"type": "token", "content": text}

    interrupts = await pending_interrupts(graph, cfg)
    # One metrics row per turn (Insights page); its tokens also count towards today's usage
    user_id, thread_id = _key_parts(key)
    _spawn(record_turn(user_id, thread_id, "paused" if interrupts else "done", (time.monotonic() - started_at) * 1000,
                       input_tokens, output_tokens, tools_used, models, cache_read, cache_write, cost))
    if interrupts:
        # A tool paused by interrupt() never emits on_tool_end; it is re-run on resume
        for open_run_id, tool_name in open_tools.items():
            _log_in_background(thread_id=key, run_id=open_run_id, status="awaiting_approval", tool_name=tool_name)
        yield _pause_event(pause_payload(interrupts))
        return
    state = await graph.aget_state(cfg)
    yield {"type": "done", "reply": final_reply(list(state.values.get("messages", []))),
           "tokens": {"input": input_tokens, "output": output_tokens, "total": input_tokens + output_tokens,
                      "cache_read": cache_read, "cache_write": cache_write,
                      "cost_usd": round(cost, 6) if cost is not None else None},
           "models": models}


def _pause_event(pause: dict) -> dict:
    return {"type": "hitl_pause", "content": pause["reply"], "tool": pause["interrupt_data"].get("tool"),
            "pending_args": pause["interrupt_data"], "interrupts": pause["interrupts"],
            "pending_count": pause["pending_count"]}


def _reply_from_event(final: dict) -> dict:
    if final["type"] == "hitl_pause":
        return {"reply": final["content"], "hitl_interrupt": True, "interrupt_data": final["pending_args"],
                "interrupts": final["interrupts"], "pending_count": final["pending_count"]}
    return {"reply": final["reply"]}


async def run_turn(graph, cfg: dict, graph_input, key: str) -> dict:
    final = None
    async for event in iter_events(graph, cfg, graph_input, key):
        final = event
    return _reply_from_event(final)


def attachment_note(attachments: list[Attachment]) -> str:
    """The line the agents read about files uploaded with this message (the upload itself is not in the thread)."""
    lines = []
    for item in attachments:
        name = re.sub(r"[\[\]\s]+", " ", item.name).strip()[:120] or "upload"
        if item.stored_file:
            lines.append(f"[Attached image '{name}'. Stored file name for analyze_image: {item.stored_file}]")
        else:
            lines.append(f"[Attached document '{name}'. Its text is saved in long-term memory.]")
    return "\n".join(lines)


def user_message(message: str, attachments: list[Attachment] | None = None) -> HumanMessage:
    """The user's turn. Attachments are described for the agents; history still shows only the typed text."""
    note = attachment_note(attachments or [])
    if not note:
        return HumanMessage(content=message)
    return HumanMessage(content=f"{message}\n\n{note}", additional_kwargs={"user_text": message})


def shown_text(message: HumanMessage) -> str:
    """What the user typed (without the attachment note the agents saw)."""
    return str(message.additional_kwargs.get("user_text", message.content))


async def resolve_input(graph, cfg, user, thread_id, message, attachments=None):
    """Returns (graph_input, early_response). A pending approval is answered from the message;
    an unclear answer re-asks instead of guessing. State is never edited while paused.
    A chat "yes"/"no" answers every pending action - all of them were shown in the preview."""
    interrupts = await pending_interrupts(graph, cfg)
    if not interrupts:
        return {"messages": [user_message(message, attachments)]}, None
    decision = classify_approval(message)
    if decision is None:
        return None, pause_payload(
            interrupts,
            '⏸️ An action is waiting for your approval. Reply "yes" to approve or "no" to cancel, '
            "or use the Approve / Reject buttons." if len(interrupts) == 1 else
            f'⏸️ {len(interrupts)} actions are waiting for your approval. Reply "yes" to approve all of them, '
            '"no" to cancel all of them, or use the buttons.',
        )
    await audit_decisions(user, thread_id, interrupts, lambda _id: decision, feedback=message)
    return resume_command(interrupts, lambda _id: decision), None


# ---------------------------------------------------------------- endpoints

@router.post("/chat")
async def chat_endpoint(request: ChatRequest, user: CurrentUser = Depends(count_message),
                        graph=Depends(get_graph)):
    cfg = graph_config(user, request.thread_id)
    key = session_key(user, request.thread_id)

    async def work():
        async with thread_guard(key):
            graph_input, early = await resolve_input(graph, cfg, user, request.thread_id, request.message,
                                                         request.attachments)
            await touch_thread(user, request.thread_id, request.message)
            if early:
                return early
            return await run_turn(graph, cfg, graph_input, key)

    try:
        return await run_detached(work())
    except ThreadBusy:
        raise HTTPException(status_code=409, detail=BUSY_DETAIL) from None
    except Exception as e:
        logger.exception("Chat error")
        _spawn(record_turn(user.id, request.thread_id, "error"))
        return {"reply": friendly_error(e), "error": True}


@router.post("/chat/approve")
async def approve_hitl(request: ApproveRequest, user: CurrentUser = Depends(limit_chat),
                       graph=Depends(get_graph)):
    """Confirms, rejects, or edits the action(s) waiting for approval.

    CONFIRM / REJECT apply to every pending action. EDIT applies `updated_args` to the action
    named by `interrupt_id` and confirms the others (all of them are shown in the preview)."""
    cfg = graph_config(user, request.thread_id)
    key = session_key(user, request.thread_id)

    async def work():
        async with thread_guard(key):
            interrupts = await pending_interrupts(graph, cfg)
            if not interrupts:
                raise HTTPException(status_code=409, detail="No action is waiting for approval.")
            ids = [item.id for item in interrupts]
            if request.interrupt_ids is not None and set(request.interrupt_ids) != set(ids):
                raise HTTPException(status_code=409, detail=STALE_DETAIL)
            target = None
            if request.action == "EDIT":
                if not request.updated_args:
                    raise HTTPException(status_code=400, detail="updated_args is required for EDIT action")
                target = request.interrupt_id or (ids[0] if len(ids) == 1 else None)
                if target is None:
                    raise HTTPException(status_code=400,
                                        detail="Several actions are pending: interrupt_id says which one to edit.")
                if target not in ids:
                    raise HTTPException(status_code=409, detail=STALE_DETAIL)

            def decide(interrupt_id):
                if request.action != "EDIT":
                    return request.action
                return {"decision": "EDIT", "args": request.updated_args} if interrupt_id == target else "CONFIRM"

            await audit_decisions(user, request.thread_id, interrupts, decide, feedback=request.feedback_message)
            await touch_thread(user, request.thread_id)
            try:
                return await run_turn(graph, cfg, resume_command(interrupts, decide), key)
            except Exception as e:
                logger.exception("Approve error")
                raise HTTPException(status_code=500, detail=friendly_error(e)) from e

    try:
        result = await run_detached(work())
    except ThreadBusy:
        raise HTTPException(status_code=409, detail=BUSY_DETAIL) from None

    status = "rejected" if request.action == "REJECT" else "resumed"
    message = {"CONFIRM": "Action approved and resumed.", "EDIT": "Action edited and resumed.",
               "REJECT": "Action rejected."}[request.action]
    return {"status": status, "message": message, **result}


@router.post("/chat/stream")
async def chat_stream_endpoint(request: ChatRequest, user: CurrentUser = Depends(count_message),
                               graph=Depends(get_graph)):
    """Streams execution events over Server-Sent Events:
    thinking, route, tool_start, tool_end, token, hitl_pause, done, error."""
    cfg = graph_config(user, request.thread_id)
    key = session_key(user, request.thread_id)
    if thread_busy(key):
        raise HTTPException(status_code=409, detail=BUSY_DETAIL)

    def sse(payload: dict) -> str:
        return f"data: {json.dumps(payload, default=str)}\n\n"

    queue: asyncio.Queue = asyncio.Queue()

    async def produce():
        # Runs in its own task: closing the tab stops the event stream, not the agent run
        try:
            async with thread_guard(key):
                graph_input, early = await resolve_input(graph, cfg, user, request.thread_id, request.message,
                                                         request.attachments)
                await touch_thread(user, request.thread_id, request.message)
                if early:
                    await queue.put(_pause_event(early))
                    return
                await queue.put({"type": "thinking", "content": "Analyzing query and planning multi-agent steps..."})
                async for event in iter_events(graph, cfg, graph_input, key):
                    await queue.put(event)
        except ThreadBusy:
            await queue.put({"type": "error", "content": BUSY_DETAIL})
        except Exception as e:
            logger.exception("Stream error")
            _spawn(record_turn(user.id, request.thread_id, "error"))
            await queue.put({"type": "error", "content": friendly_error(e)})
        finally:
            await queue.put(None)

    task = asyncio.create_task(produce())
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)

    async def event_generator():
        while (event := await queue.get()) is not None:
            yield sse(event)

    return StreamingResponse(event_generator(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/chat/history/{thread_id}")
async def get_chat_history(thread_id: str, user: CurrentUser = Depends(get_current_user), graph=Depends(get_graph)):
    _validate_thread(thread_id)
    cfg = graph_config(user, thread_id)
    state = await graph.aget_state(cfg)
    history = []
    for message in (state.values or {}).get("messages", []) if state else []:
        # Only what the user actually saw: no tool results, no tool-call stubs
        if isinstance(message, HumanMessage):
            history.append({"role": "user", "content": shown_text(message)})
        elif isinstance(message, AIMessage) and message.content and not message.tool_calls:
            history.append({"role": "assistant", "content": str(message.content)})
    interrupts = await pending_interrupts(graph, cfg)
    return {"history": history, "pending": pause_payload(interrupts) if interrupts else None,
            "busy": thread_busy(session_key(user, thread_id))}


@router.delete("/chat/history/{thread_id}")
async def delete_chat_history(thread_id: str, user: CurrentUser = Depends(get_current_user), graph=Depends(get_graph)):
    _validate_thread(thread_id)
    key = session_key(user, thread_id)
    try:
        async with thread_guard(key):  # never delete under a running turn
            # Deletes exactly this thread (all checkpoints and subgraph namespaces) - no key patterns
            await graph.checkpointer.adelete_thread(key)
            if AsyncSessionLocal:
                async with AsyncSessionLocal() as session:
                    await session.execute(delete(EpisodicLog).where(EpisodicLog.thread_id == key))
                    await session.execute(delete(ChatThread).where(ChatThread.user_id == user.id,
                                                                   ChatThread.thread_id == thread_id))
                    await session.commit()
    except ThreadBusy:
        raise HTTPException(status_code=409, detail=BUSY_DETAIL) from None
    return {"status": "success", "message": f"Deleted thread {thread_id}"}


@router.get("/chat/threads")
async def list_threads(limit: int = 100, user: CurrentUser = Depends(get_current_user)):
    """The caller's conversations for the history sidebar, most recently active first."""
    if not AsyncSessionLocal:
        return {"threads": []}
    limit = max(1, min(limit, 200))
    async with AsyncSessionLocal() as session:
        rows = (await session.execute(
            select(ChatThread).where(ChatThread.user_id == user.id)
            .order_by(ChatThread.updated_at.desc(), ChatThread.id.desc()).limit(limit)
        )).scalars().all()
    return {"threads": [{
        "thread_id": r.thread_id,
        "title": r.title,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    } for r in rows]}


@router.patch("/chat/threads/{thread_id}")
async def rename_thread(thread_id: str, request: RenameRequest, user: CurrentUser = Depends(get_current_user)):
    _validate_thread(thread_id)
    if not AsyncSessionLocal:
        raise HTTPException(status_code=503, detail="Database not configured.")
    async with AsyncSessionLocal() as session:
        row = (await session.execute(
            select(ChatThread).where(ChatThread.user_id == user.id, ChatThread.thread_id == thread_id)
        )).scalars().first()
        if row is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        row.title = re.sub(r"\s+", " ", request.title).strip()[:80]
        await session.commit()
        return {"thread_id": thread_id, "title": row.title}


def _validate_thread(thread_id: str):
    if not re.fullmatch(THREAD_ID_PATTERN, thread_id):
        raise HTTPException(status_code=422, detail="Invalid thread_id")
