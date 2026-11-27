from langgraph.prebuilt import create_react_agent

from app.ai import prompts
from app.ai.llm import agent_prompt, get_worker_llm
from app.ai.tools.vision import analyze_image

SYSTEM_PROMPT = prompts.VISION


def build_vision_agent(llm=None):
    return create_react_agent(
        llm or get_worker_llm(),
        tools=[analyze_image],
        prompt=agent_prompt(SYSTEM_PROMPT),
        name="vision_agent",
    )
