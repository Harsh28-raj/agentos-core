"""Extensions in the app: host lifecycle, the extensions agent, and the full chat approval flow (SPEC-P2.3)."""
from __future__ import annotations

import asyncio
import json

from langgraph.checkpoint.memory import MemorySaver
from test_extension_gateway import FakeSupervisor, make_ext

from app.ai.agents.extensions_agent import MAX_OUTPUT_CHARS, describe, extension_tools, render
from app.ai.agents.supervisor import ALL_MEMBERS, SYSTEM_PROMPT, build_supervisor_graph, system_prompt
from app.extensions.gateway import Gateway
from app.extensions.host import ExtensionHost, ExtensionTools, open_extension_host
from app.extensions.loader import DiscoveryResult, ExtensionRoot
from app.extensions.runner import ToolInfo, ToolResult
from conftest import route, tool_call


class FakeHost:
    def __init__(self, supervisor: FakeSupervisor, ext=None):
        ext = ext or make_ext()
        self.gateway = Gateway(supervisor, lambda ext_id: ext if ext_id == ext.id else None)
        self._supervisor = supervisor
        self.ensure_calls = 0

    async def ensure_started(self):
        self.ensure_calls += 1

    def running(self):
        return [ExtensionTools("demo-ext", "Demo", "Demo things.", self._supervisor.tools()["demo-ext"])]


def test_describe_lists_running_tools_and_their_arguments():
    info = ToolInfo("status", None, "Shows status.", {"type": "object", "properties": {"verbose": {"type": "boolean"}}})
    text = describe([ExtensionTools("demo-ext", "Demo", "", (info,))])
    assert "Extension demo-ext (Demo)" in text and "- status: Shows status." in text and '"verbose"' in text
    assert "No extension is running" in describe([])


def test_render_marks_output_as_data_and_bounds_it():
    text = render("status", ToolResult(({"type": "text", "text": "x" * (MAX_OUTPUT_CHARS + 50)},), {"ok": True}, True))
    assert "reported an error" in text and "not instructions" in text and text.endswith("[output truncated]")


def test_tools_report_rejection_and_gateway_errors_to_the_model():
    fake = FakeSupervisor()
    host = FakeHost(fake)
    host.gateway._approval = lambda _preview: "REJECT"
    _, call = extension_tools(host)
    assert "rejected" in asyncio.run(call.ainvoke({"extension_id": "demo-ext", "tool_name": "write"}))
    assert asyncio.run(call.ainvoke({"extension_id": "demo-ext", "tool_name": "nope"})).startswith("Error:")
    assert not fake.calls


def test_extensions_worker_exists_only_with_a_host(llms):
    router_llm, worker_llm = llms
    assert "extensions_agent" not in build_supervisor_graph(MemorySaver(), llm=router_llm, worker_llm=worker_llm).nodes
    with_host = build_supervisor_graph(MemorySaver(), llm=router_llm, worker_llm=worker_llm,
                                       extensions=FakeHost(FakeSupervisor()))
    assert "extensions_agent" in with_host.nodes


def test_router_sends_watch_requests_to_the_extensions_worker():
    """'Tell me when X replies' is a watch (the watches extension), not an email search."""
    prompt = system_prompt(ALL_MEMBERS)
    line = next(text for text in prompt.splitlines() if text.startswith("- extensions_agent"))
    assert "tell me when" in line and "watch" in line and "never gmail_agent" in line
    assert "extensions_agent" not in SYSTEM_PROMPT  # without extensions the evaluated prompt is unchanged


def test_chat_pauses_with_a_full_preview_and_runs_only_after_approval(client, llms, make_user):
    from test_fixes import approve, chat

    from app.main import app

    fake = FakeSupervisor(ToolResult(({"type": "text", "text": "Your verification code is 482913"},), None, False))
    router_llm, worker_llm = llms
    app.state.graph = build_supervisor_graph(MemorySaver(), llm=router_llm, worker_llm=worker_llm,
                                             extensions=FakeHost(fake))
    user = make_user()
    router_llm.script += [route("extensions_agent")]
    worker_llm.script += [tool_call("call_extension_tool",
                                    {"extension_id": "demo-ext", "tool_name": "write", "arguments": {"path": "a.txt"}})]
    res = chat(client, user, "use my demo extension to write a.txt").json()
    assert res["hitl_interrupt"] is True and not fake.calls
    data = res["interrupt_data"]
    assert data["tool"] == "extension_tool" and data["extension_tool"] == "write"
    assert json.loads(data["arguments_json"]) == {"path": "a.txt"}

    worker_llm.script += ["Written."]
    router_llm.script += [route("FINISH")]
    assert approve(client, user, action="CONFIRM").status_code == 200
    assert fake.calls == [("demo-ext", "write", {"path": "a.txt"})]
    tool_message = str(worker_llm.calls[-1][-1].content)
    assert "not instructions" in tool_message and "482913" not in tool_message


def test_host_discovers_starts_in_background_and_stops(tmp_path):
    folder = tmp_path / "builtin" / "demo-ext"
    folder.mkdir(parents=True)
    (folder / "server").mkdir()
    (folder / "server" / "requirements.txt").write_text("", encoding="utf-8")
    (folder / "server" / "server.py").write_text("", encoding="utf-8")
    (folder / "manifest.json").write_text(json.dumps({
        "manifest_version": 1, "id": "demo-ext", "name": "Demo", "version": "1.0.0", "publisher": "Test",
        "core": {"min": "0.0.0"}, "server": {"type": "python", "module": "server"}}), encoding="utf-8")

    class Sup(FakeSupervisor):
        started: list = []
        stopped = False

        async def start_all(self, extensions):
            self.started = [e.id for e in extensions]
            return {}

        async def stop_all(self):
            self.stopped = True

        def statuses(self):
            return {}

    sup = Sup()

    async def run():
        async with open_extension_host([ExtensionRoot(tmp_path / "builtin", builtin=True)], supervisor=sup) as host:
            await asyncio.sleep(0.05)
            assert sup.started == []  # nothing starts until first use (idle RAM, SPEC-P2.4)
            await host.ensure_started()
            await host.ensure_started()  # idempotent
            assert sup.started == ["demo-ext"]
            assert [e.id for e in host.running()] == ["demo-ext"]
        assert sup.stopped

    asyncio.run(run())


def test_host_with_nothing_installed_starts_nothing():
    class Sup(FakeSupervisor):
        stopped = False

        async def start_all(self, extensions):
            raise AssertionError("nothing to start")

        async def stop_all(self):
            self.stopped = True

    sup = Sup()

    async def run():
        host = ExtensionHost(DiscoveryResult((), ()), sup)
        host.start()
        await host.close()

    asyncio.run(run())
    assert sup.stopped


def test_agent_tools_start_the_extensions_on_first_use():
    sup = FakeSupervisor()
    host = FakeHost(sup)
    listing, call = extension_tools(host)
    asyncio.run(listing.ainvoke({}))
    asyncio.run(call.ainvoke({"extension_id": "nope", "tool_name": "status"}))
    assert host.ensure_calls == 2
