from langgraph.prebuilt import create_react_agent

from app.ai import prompts
from app.ai.llm import agent_prompt, get_llm
from app.ai.llm_wrapper import FallbackLLMWrapper
from app.ai.tools import calculator_tool, get_current_weather, recall_fact, remember_fact, web_search_tool

SYSTEM_PROMPT = prompts.RESEARCH


def build_research_agent(llm=None):
    return create_react_agent(
        llm or FallbackLLMWrapper(get_llm()),
        tools=[get_current_weather, calculator_tool, web_search_tool, remember_fact, recall_fact],
        prompt=agent_prompt(SYSTEM_PROMPT),
        name="research_agent",
    )
