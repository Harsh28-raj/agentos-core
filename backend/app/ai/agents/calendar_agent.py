from langgraph.prebuilt import create_react_agent

from app.ai import prompts
from app.ai.llm import agent_prompt, get_llm
from app.ai.llm_wrapper import FallbackLLMWrapper
from app.ai.tools.calendar_tools import check_calendar_availability, create_calendar_event

SYSTEM_PROMPT = prompts.CALENDAR


def build_calendar_agent(llm=None):
    return create_react_agent(
        llm or FallbackLLMWrapper(get_llm()),
        tools=[check_calendar_availability, create_calendar_event],
        prompt=agent_prompt(SYSTEM_PROMPT),
        name="calendar_agent",
    )
