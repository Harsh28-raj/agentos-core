from langchain.agents import create_agent

from app.ai import prompts
from app.ai.llm import AgentContext, get_worker_llm
from app.ai.tools.vision import analyze_image

SYSTEM_PROMPT = prompts.VISION


def build_vision_agent(llm=None):
    return create_agent(
        llm or get_worker_llm(),
        tools=[analyze_image],
        middleware=[AgentContext(SYSTEM_PROMPT)],
        name="vision_agent",
    )
