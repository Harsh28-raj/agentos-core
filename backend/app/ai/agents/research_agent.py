from langchain.agents import create_agent

from app.ai import prompts
from app.ai.llm import AgentContext, get_worker_llm
from app.ai.tools import calculator_tool, get_current_weather, recall_fact, remember_fact, web_search_tool

SYSTEM_PROMPT = prompts.RESEARCH


def build_research_agent(llm=None):
    return create_agent(
        llm or get_worker_llm(),
        tools=[get_current_weather, calculator_tool, web_search_tool, remember_fact, recall_fact],
        middleware=[AgentContext(SYSTEM_PROMPT)],
        name="research_agent",
    )
