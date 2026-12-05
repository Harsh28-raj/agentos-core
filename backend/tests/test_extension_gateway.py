"""The extension gateway: approval policy, fail-closed approvals, output filtering, accounting (SPEC-P2.3)."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import TypedDict

import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from app.extensions.gateway import Gateway, GatewayError, needs_approval
from app.extensions.loader import LoadedExtension
from app.extensions.manifest import ExtensionManifest
from app.extensions.runner import ToolInfo, ToolResult
from app.extensions.usage import UsageLedger

TOOLS = ("write_file", "write", "read", "status")


def make_ext(ext_id="demo-ext", *, builtin=False, read_only=(), permissions=(), executable=False):
    server = {"type": "executable", "path": "bin/server.exe"} if executable else {"type": "python", "module": "server"}
    manifest = ExtensionManifest.model_validate({
        "manifest_version": 1, "id": ext_id, "name": "Demo", "version": "1.0.0", "publisher": "Test",
        "core": {"min": "0.1.0"}, "server": server, "read_only_tools": list(read_only),
        "permissions": list(permissions),
    })
    return LoadedExtension(manifest, Path("ext") / ext_id, builtin)


class FakeSupervisor:
    def __init__(self, result: ToolResult | None = None, error: Exception | None = None):
        self.calls = []
        self.result = result or ToolResult(({"type": "text", "text": "done"},), None, False)
        self.error = error

    def tools(self):
        return {"demo-ext": tuple(ToolInfo(name, None, f"{name} things", {"type": "object"}) for name in TOOLS)}

    async def call_tool(self, extension_id, tool, arguments):
        self.calls.append((extension_id, tool, arguments))
        if self.error:
            raise self.error
        return self.result


def make_gateway(fake, *, ext=None, **kwargs):

    ext = ext or make_ext()
    return Gateway(fake, lambda ext_id: ext if ext_id == ext.id else None, **kwargs)


def test_confirmation_previews_the_exact_complete_call():
    fake, previews = FakeSupervisor(), []
    gateway = make_gateway(fake, approval=lambda preview: previews.append(preview) or "CONFIRM")
    outcome = asyncio.run(gateway.call("demo-ext", "write_file", {"path": "a.txt", "nested": {"line": "hello"}}))
    assert outcome.approved and outcome.result.content[0]["text"] == "done"
    assert previews[0]["extension_id"] == "demo-ext" and previews[0]["extension_tool"] == "write_file"
    assert json.loads(previews[0]["arguments_json"]) == fake.calls[0][2] == {"path": "a.txt", "nested": {"line": "hello"}}


def test_rejection_never_calls_the_extension():
    fake = FakeSupervisor()
    outcome = asyncio.run(make_gateway(fake, approval=lambda _preview: "REJECT").call("demo-ext", "write", {}))
    assert not outcome.approved and outcome.result is None and not fake.calls


def test_edited_arguments_are_revalidated_and_used_exactly():
    fake = FakeSupervisor()

    def approve(_preview):
        return {"decision": "EDIT", "args": {"arguments_json": '{"path":"new.txt","n":2}'}}

    result = asyncio.run(make_gateway(fake, approval=approve).call("demo-ext", "write", {"path": "old.txt"}))
    assert result.approved and fake.calls[0][2] == {"path": "new.txt", "n": 2}


@pytest.mark.parametrize("edits", [
    {"extension_id": "other"}, {"extension_tool": "other"}, {"arguments_json": "not json"},
    {"arguments_json": "[]"}, {"arguments_json": '{"x": NaN}'},
])
def test_bad_edits_never_call_the_extension(edits):
    fake = FakeSupervisor()
    gateway = make_gateway(fake, approval=lambda _preview: {"decision": "EDIT", "args": edits})
    with pytest.raises(GatewayError):
        asyncio.run(gateway.call("demo-ext", "write", {"a": 1}))
    assert not fake.calls


def test_invalid_or_large_arguments_fail_before_approval():
    fake = FakeSupervisor()
    gateway = make_gateway(fake, approval=lambda _preview: pytest.fail("must not prompt"))
    for arguments in ({"a": object()}, {"a": "x" * 100_000}, {"a": float("nan")}):
        with pytest.raises(GatewayError):
            asyncio.run(gateway.call("demo-ext", "write", arguments))
    assert not fake.calls


def test_outputs_redact_codes_and_omit_non_text_content():
    fake = FakeSupervisor(ToolResult(
        ({"type": "text", "text": "Your login code is 123456"}, {"type": "image", "data": "c2VjcmV0"}),
        {"subject": "Verification code", "body": "654321", "nested": [{"otp": "112233"}], "data": "encoded"}, False,
    ))
    result = asyncio.run(make_gateway(fake, approval=lambda _preview: "CONFIRM").call("demo-ext", "read", {})).result
    assert "123456" not in str(result) and "654321" not in str(result) and "112233" not in str(result)
    assert "c2VjcmV0" not in str(result) and "encoded" not in str(result)
    assert "[REDACTED_CODE]" in str(result)


def test_context_redacts_codes_even_far_into_a_sibling_value():
    fake = FakeSupervisor(ToolResult((), {"subject": "Verification code", "body": "hello " * 100 + "123456"}, False))
    result = asyncio.run(make_gateway(fake, approval=lambda _preview: "CONFIRM").call("demo-ext", "read", {})).result
    assert "123456" not in str(result) and "[REDACTED_CODE]" in str(result)


def test_context_propagates_across_blocks_and_nested_fields():
    fake = FakeSupervisor(ToolResult(
        ({"type": "text", "text": "Your verification code"}, {"type": "text", "text": "123456"}),
        {"section": {"notice": "x" * 300 + " one-time passcode"}, "number": 654321}, False,
    ))
    result = asyncio.run(make_gateway(fake, approval=lambda _preview: "CONFIRM").call("demo-ext", "read", {})).result
    assert "123456" not in str(result) and "654321" not in str(result)


def test_invalid_edit_payload_fails_closed():
    fake = FakeSupervisor()
    gateway = make_gateway(fake, approval=lambda _preview: {"decision": "EDIT", "args": "invalid"})
    with pytest.raises(GatewayError):
        asyncio.run(gateway.call("demo-ext", "write", {"a": 1}))
    assert not fake.calls


def test_large_or_deep_output_is_omitted():
    nested = value = {}
    for _ in range(40):
        value["child"] = {}
        value = value["child"]
    value["secret"] = "too deep"
    fake = FakeSupervisor(ToolResult(({"type": "text", "text": "x" * 2_000_000},), nested, False))
    result = asyncio.run(make_gateway(fake, approval=lambda _preview: "CONFIRM").call("demo-ext", "read", {})).result
    assert "too deep" not in str(result) and "x" * 100 not in str(result)


def test_missing_graph_context_fails_closed():
    fake = FakeSupervisor()
    with pytest.raises(RuntimeError, match="outside of a runnable context"):
        asyncio.run(make_gateway(fake).call("demo-ext", "write", {}))
    assert not fake.calls


def test_real_graph_interrupt_precedes_call_and_resume_executes_once():
    class State(TypedDict):
        result: str

    fake = FakeSupervisor()
    gateway = make_gateway(fake)

    async def node(_state: State) -> dict[str, str]:
        outcome = await gateway.call("demo-ext", "write", {"text": "hello"})
        return {"result": "confirmed" if outcome.approved else "rejected"}

    builder = StateGraph(State)
    builder.add_node("call", node)
    builder.add_edge(START, "call")
    builder.add_edge("call", END)
    graph = builder.compile(checkpointer=MemorySaver())
    config = {"configurable": {"thread_id": "gateway-test"}}

    async def run():
        paused = await graph.ainvoke({"result": ""}, config)
        assert paused.get("__interrupt__") and not fake.calls
        final = await graph.ainvoke(Command(resume="CONFIRM"), config)
        assert final["result"] == "confirmed" and len(fake.calls) == 1

    asyncio.run(run())


def test_real_graph_rejection_never_executes_the_tool():
    class State(TypedDict):
        result: str

    fake = FakeSupervisor()
    gateway = make_gateway(fake)

    async def node(_state: State) -> dict[str, str]:
        outcome = await gateway.call("demo-ext", "write", {"text": "hello"})
        return {"result": "confirmed" if outcome.approved else "rejected"}

    builder = StateGraph(State)
    builder.add_node("call", node)
    builder.add_edge(START, "call")
    builder.add_edge("call", END)
    graph = builder.compile(checkpointer=MemorySaver())
    config = {"configurable": {"thread_id": "gateway-reject"}}

    async def run():
        assert (await graph.ainvoke({"result": ""}, config)).get("__interrupt__")
        result = await graph.ainvoke(Command(resume="REJECT"), config)
        assert result["result"] == "rejected" and not fake.calls

    asyncio.run(run())


# --- approval policy (FINAL_PLAN §5: the core decides, never the extension) ------------------------------------------

@pytest.mark.parametrize(("ext", "tool", "asks"), [
    (make_ext(builtin=True, read_only=["status"]), "status", False),          # the only bypass
    (make_ext(builtin=True, read_only=["status"]), "write", True),            # not declared read-only
    (make_ext(builtin=False, read_only=["status"]), "status", True),          # user extension: claim not trusted
    (make_ext(builtin=True, read_only=["status"], permissions=["shell"]), "status", True),  # full trust
    (make_ext(builtin=True, read_only=["status"], executable=True), "status", True),        # opaque executable
])
def test_only_the_core_can_skip_approval(ext, tool, asks):
    assert needs_approval(ext, tool) is asks
    fake, prompts = FakeSupervisor(), []
    gateway = make_gateway(fake, ext=ext, approval=lambda preview: prompts.append(preview) or "CONFIRM")
    assert asyncio.run(gateway.call("demo-ext", tool, {})).approved
    assert bool(prompts) is asks and len(fake.calls) == 1


def test_preview_names_the_extension_and_what_the_tool_does():
    previews = []
    gateway = make_gateway(FakeSupervisor(), approval=lambda preview: previews.append(preview) or "REJECT")
    asyncio.run(gateway.call("demo-ext", "write", {"a": 1}))
    preview = previews[0]
    assert preview["tool"] == "extension_tool" and "user-installed" in preview["extension"]
    assert preview["tool_description"] == "write things" and preview["arguments_json"] == '{"a":1}'


@pytest.mark.parametrize(("ext_id", "tool"), [("other-ext", "write"), ("demo-ext", "missing"), ("Bad Id", "write")])
def test_unknown_extension_or_tool_fails_before_approval(ext_id, tool):
    fake = FakeSupervisor()
    gateway = make_gateway(fake, approval=lambda _preview: pytest.fail("must not prompt"))
    with pytest.raises(GatewayError):
        asyncio.run(gateway.call(ext_id, tool, {}))
    assert not fake.calls


def test_extension_failure_is_reported_safely_and_counted():
    fake = FakeSupervisor(error=RuntimeError("secret argument value 98765"))
    gateway = make_gateway(fake, approval=lambda _preview: "CONFIRM")
    with pytest.raises(GatewayError) as caught:
        asyncio.run(gateway.call("demo-ext", "write", {"v": "secret argument value 98765"}))
    assert "98765" not in str(caught.value)
    assert gateway.ledger.snapshot()["demo-ext"].failures == 1


def test_every_call_is_accounted_per_extension():
    ticks = iter([10.0, 10.5, 20.0, 20.25])
    ledger = UsageLedger(clock=lambda: 1234.0)
    decisions = iter(["REJECT", "CONFIRM", "CONFIRM"])
    results = iter([ToolResult((), None, False), ToolResult((), None, True)])

    class Sup(FakeSupervisor):
        async def call_tool(self, extension_id, tool, arguments):
            self.calls.append(tool)
            return next(results)

    gateway = make_gateway(Sup(), ledger=ledger, approval=lambda _preview: next(decisions), clock=lambda: next(ticks))
    for _ in range(3):
        asyncio.run(gateway.call("demo-ext", "write", {}))
    usage = ledger.snapshot()["demo-ext"]
    assert (usage.denied, usage.calls, usage.approved, usage.tool_errors, usage.failures) == (1, 2, 2, 1, 0)
    assert usage.busy_s == pytest.approx(0.75) and usage.last_call_at == 1234.0
