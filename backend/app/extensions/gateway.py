"""The one door to extension tools (SPEC-P2.3, FINAL_PLAN §5).

Every extension tool call goes through `Gateway.call`, which
1. checks the extension and tool exist and the arguments are a bounded JSON object,
2. pauses with `interrupt()` and a full preview unless the core itself can treat the tool as read-only
   (`needs_approval`): an extension is never trusted to ask for approval on its own,
3. calls the running extension through the supervisor, with only the approved (possibly edited) arguments,
4. filters the result (OTP redaction, binary content omitted: `output_filter.py`),
5. records the call per extension (`usage.py`).
Errors never echo arguments, results or extension internals.
"""
from __future__ import annotations

import json
import math
import re
import time
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from typing import Any, Protocol

from langgraph.types import interrupt

from app.core.hitl import resolve_approval

from .loader import LoadedExtension
from .output_filter import filter_result
from .runner import ToolInfo, ToolResult
from .usage import CallOutcome, UsageLedger

_EXTENSION_ID = re.compile(r"[a-z0-9][a-z0-9-]{1,62}[a-z0-9]\Z")
_TOOL = re.compile(r"[A-Za-z0-9_.-]{1,64}\Z")
_MAX_ARGUMENT_BYTES = 32_768
_MAX_NODES = 10_000
_MAX_DEPTH = 20
_PREVIEW_TOOL = "extension_tool"


class GatewayError(ValueError):
    """A request cannot safely pass the extension gateway. Messages are safe to show to the user and the model."""


class ToolCaller(Protocol):
    """The part of the supervisor the gateway needs."""

    def tools(self) -> Mapping[str, tuple[ToolInfo, ...]]: ...
    async def call_tool(self, extension_id: str, tool: str, arguments: Mapping[str, Any]) -> ToolResult: ...


ExtensionLookup = Callable[[str], LoadedExtension | None]


class ApprovedCalls(Protocol):
    """Where the gateway records that an approved call is running (`HostTokens`, SPEC-P5.3)."""

    def approved_call(self, extension_id: str) -> AbstractContextManager[None]: ...


@dataclass(frozen=True, slots=True)
class GatewayOutcome:
    approved: bool  # False: the user rejected the call and the extension was never called
    result: ToolResult | None


def needs_approval(ext: LoadedExtension, tool: str) -> bool:
    """A tool is side-effecting unless the core can treat it as read-only. The core accepts a manifest's read-only
    claim only from a built-in extension (shipped and reviewed with the core) that is not full trust (no shell, no
    opaque executable). User extensions always ask until signing and permissions (P3.1/P3.2) give a better basis."""
    manifest = ext.manifest
    return not (ext.builtin and not manifest.full_trust and tool in manifest.read_only_tools)


def _argument_json(arguments: Any) -> str:
    if not isinstance(arguments, dict):
        raise GatewayError("Tool arguments must be a JSON object.")
    stack: list[tuple[Any, int]] = [(arguments, 0)]
    nodes = chars = 0
    while stack:
        value, depth = stack.pop()
        nodes += 1
        if nodes > _MAX_NODES or depth > _MAX_DEPTH:
            raise GatewayError("Tool arguments are too complex.")
        if isinstance(value, dict):
            if len(stack) + len(value) > _MAX_NODES or any(not isinstance(k, str) for k in value):
                raise GatewayError("Tool arguments must be bounded JSON.")
            chars += sum(len(k) for k in value)
            stack.extend((item, depth + 1) for item in value.values())
        elif isinstance(value, list):
            if len(stack) + len(value) > _MAX_NODES:
                raise GatewayError("Tool arguments must be bounded JSON.")
            stack.extend((item, depth + 1) for item in value)
        elif isinstance(value, str):
            chars += len(value)
        elif isinstance(value, float) and not math.isfinite(value):
            raise GatewayError("Tool arguments must be valid JSON.")
        elif value is not None and not isinstance(value, (str, int, float, bool)):
            raise GatewayError("Tool arguments must be valid JSON.")
        if chars > _MAX_ARGUMENT_BYTES:
            raise GatewayError("Tool arguments are too large.")
    try:
        serialized = json.dumps(arguments, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        size = len(serialized.encode("utf-8"))
    except (TypeError, ValueError, RecursionError, UnicodeError):
        raise GatewayError("Tool arguments must be valid JSON.") from None
    if size > _MAX_ARGUMENT_BYTES:
        raise GatewayError("Tool arguments are too large.")
    return serialized


def _reject_constant(_value: str) -> Any:
    raise ValueError("NaN and Infinity are not JSON")


def _edited_arguments(edits: dict[str, Any], original: str) -> dict[str, Any]:
    if set(edits) - {"arguments_json"}:
        raise GatewayError("Only the argument JSON can be edited.")
    encoded = edits.get("arguments_json", original)
    if not isinstance(encoded, str) or len(encoded) > _MAX_ARGUMENT_BYTES:
        raise GatewayError("Edited arguments must be a bounded JSON object.")
    try:
        value = json.loads(encoded, parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        raise GatewayError("Edited arguments must be a valid JSON object.") from None
    return json.loads(_argument_json(value))


class Gateway:
    """Approval, filtering and accounting in front of the extension supervisor."""

    def __init__(self, supervisor: ToolCaller, lookup: ExtensionLookup, *, ledger: UsageLedger | None = None,
                 approval: Callable[[dict[str, Any]], Any] = interrupt,
                 clock: Callable[[], float] = time.monotonic, approved_calls: ApprovedCalls | None = None) -> None:
        """`approval` is LangGraph's `interrupt` (the call must run inside a graph node); tests inject a function.
        `approved_calls` lets the host API allow writes only inside an approved call (SPEC-P5.3)."""
        self._supervisor, self._lookup = supervisor, lookup
        self._approved_calls = approved_calls
        self.ledger = ledger or UsageLedger()
        self._approval, self._clock = approval, clock

    def _tool(self, extension_id: str, tool: str) -> tuple[LoadedExtension, ToolInfo]:
        if (not isinstance(extension_id, str) or not isinstance(tool, str)
                or not _EXTENSION_ID.fullmatch(extension_id) or not _TOOL.fullmatch(tool)):
            raise GatewayError("Invalid extension or tool identifier.")
        ext = self._lookup(extension_id)
        info = next((t for t in self._supervisor.tools().get(extension_id, ()) if t.name == tool), None)
        if ext is None or info is None:
            raise GatewayError(f"Extension {extension_id} is not running or has no tool named {tool}.")
        return ext, info

    def _ask(self, ext: LoadedExtension, info: ToolInfo, encoded: str) -> tuple[bool, dict[str, Any]]:
        response = self._approval({
            "message": f"Awaiting approval to run {info.name} from {ext.manifest.name}",
            "tool": _PREVIEW_TOOL,
            "action": "Run extension tool",
            "extension": f"{ext.manifest.name} ({ext.id}, {'built-in' if ext.builtin else 'user-installed'})",
            "extension_id": ext.id,
            "extension_tool": info.name,
            "tool_description": info.description[:500],
            "arguments_json": encoded,
        })
        if (isinstance(response, dict) and str(response.get("decision", "")).upper() == "EDIT"
                and not isinstance(response.get("args"), dict)):
            raise GatewayError("Edited arguments must be a JSON object.")
        return resolve_approval(response)

    def _scope(self, extension_id: str, approved: bool) -> AbstractContextManager[None]:
        if approved and self._approved_calls is not None:
            return self._approved_calls.approved_call(extension_id)
        return nullcontext()

    async def call(self, extension_id: str, tool: str, arguments: dict[str, Any]) -> GatewayOutcome:
        ext, info = self._tool(extension_id, tool)
        encoded = _argument_json(arguments)
        asked = needs_approval(ext, tool)
        if asked:
            approved, edits = self._ask(ext, info, encoded)
            if not approved:
                self.ledger.record(ext.id, CallOutcome.DENIED)
                return GatewayOutcome(False, None)
            approved_arguments = _edited_arguments(edits, encoded)
        else:
            approved_arguments = json.loads(encoded)
        started = self._clock()
        try:
            with self._scope(ext.id, asked):
                result = await self._supervisor.call_tool(ext.id, tool, approved_arguments)
        except Exception:
            # Extension errors can contain sensitive tool arguments or output; never return raw details.
            self.ledger.record(ext.id, CallOutcome.FAILED, duration_s=self._clock() - started, approved=asked)
            raise GatewayError(f"The extension tool {tool} could not be run.") from None
        outcome = CallOutcome.TOOL_ERROR if result.is_error else CallOutcome.OK
        self.ledger.record(ext.id, outcome, duration_s=self._clock() - started, approved=asked)
        return GatewayOutcome(True, filter_result(result))
