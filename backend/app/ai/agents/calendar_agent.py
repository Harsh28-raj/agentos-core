from langchain.agents import create_agent

from app.ai import prompts
from app.ai.llm import AgentContext, get_worker_llm
from app.ai.tools.calendar_tools import (
    check_calendar_availability,
    create_calendar_event,
    list_calendar_events,
)

SYSTEM_PROMPT = prompts.CALENDAR


def build_calendar_agent(llm=None):
    return create_agent(
        llm or get_worker_llm(),
        tools=[list_calendar_events, check_calendar_availability, create_calendar_event],
        middleware=[AgentContext(SYSTEM_PROMPT)],
        name="calendar_agent",
    )
