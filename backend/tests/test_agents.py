"""Worker agents built with `create_agent` (D-38): each model call gets the shared rules, the role prompt and the
clock, only the safe tail of the history, and the reply is named after the worker (the router relies on that)."""
import asyncio

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.ai import prompts
from app.ai.agents.gmail_agent import build_gmail_agent
from app.ai.llm_wrapper import FallbackLLMWrapper, parse_fallback_json
from app.core import config
from conftest import ScriptedChatModel


def _history(turns: int):
    messages = []
    for i in range(turns):
        messages += [HumanMessage(content=f"question {i}"), AIMessage(content=f"answer {i}")]
    return messages


def _run(agent, messages, use_async):
    payload = {"messages": messages}
    return asyncio.run(agent.ainvoke(payload)) if use_async else agent.invoke(payload)


def test_every_model_call_gets_the_prompt_and_only_the_history_window(monkeypatch):
    monkeypatch.setattr(config, "CONTEXT_WINDOW_MESSAGES", 6)
    for use_async in (False, True):
        llm = ScriptedChatModel(script=["done"])
        agent = build_gmail_agent(llm)
        history = [*_history(10), HumanMessage(content="latest")]
        result = _run(agent, history, use_async)

        sent = llm.calls[0]
        system = sent[0]
        assert isinstance(system, SystemMessage)
        assert system.content.startswith(prompts.BASE_RULES) and prompts.GMAIL.strip() in system.content
        assert "# Current date" in system.content
        assert [m.content for m in sent[1:]] == [m.content for m in history[-5:]]  # starts at a human message
        assert len(result["messages"]) == len(history) + 1                           # stored history untouched
        assert result["messages"][-1].name == "gmail_agent"                          # the router needs the name


def test_recovered_text_tool_calls_are_marked_as_tool_calls():
    """create_agent's tool node rejects a call without "type" (it raised "No AIMessage found in input")."""
    msg = parse_fallback_json(AIMessage(content='{"name": "search_emails", "parameters": {"query": "x"}}'),
                              {"search_emails"})
    assert msg.tool_calls[0]["type"] == "tool_call"


def test_text_tool_call_runs_the_tool_and_continues_the_agent(monkeypatch):
    seen = []
    monkeypatch.setattr("app.ai.tools.gmail.gmail_service", lambda *a, **k: seen.append(a) or (_ for _ in ()).throw(
        RuntimeError("no google in tests")))
    llm = ScriptedChatModel(script=['{"name": "search_emails", "parameters": {"query": "x"}}', "I couldn't search."])
    result = _run(build_gmail_agent(FallbackLLMWrapper(llm)), [HumanMessage(content="search my mail")], True)
    kinds = [type(m).__name__ for m in result["messages"]]
    assert kinds == ["HumanMessage", "AIMessage", "ToolMessage", "AIMessage"]
    assert result["messages"][-1].content == "I couldn't search."


def test_gmail_agent_knows_the_users_own_address(monkeypatch):
    """"Send it to myself" asked the user for their address although Gmail is connected (part-by-part testing)."""
    from unittest.mock import MagicMock

    from app.ai.tools.gmail import get_my_email_address

    svc = MagicMock()
    svc.users.return_value.getProfile.return_value.execute.return_value = {"emailAddress": "owner@example.com"}
    monkeypatch.setattr("app.ai.tools.gmail.gmail_service", lambda uid: svc)
    assert "owner@example.com" in get_my_email_address.invoke({}, config={"configurable": {"user_id": 1}})
    svc.users.return_value.getProfile.assert_called_once_with(userId="me")
    tools = build_gmail_agent(ScriptedChatModel(script=["ok"])).nodes["tools"].bound.tools_by_name
    assert "get_my_email_address" in tools

    monkeypatch.setattr("app.ai.tools.gmail.gmail_service", lambda uid: (_ for _ in ()).throw(RuntimeError("offline")))
    assert get_my_email_address.invoke({}, config={"configurable": {"user_id": 1}}).startswith("Gmail API Error")
