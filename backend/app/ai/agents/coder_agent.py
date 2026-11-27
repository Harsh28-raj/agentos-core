from langgraph.prebuilt import create_react_agent

from app.ai import prompts
from app.ai.llm import agent_prompt, get_llm
from app.ai.llm_wrapper import FallbackLLMWrapper
from app.ai.tools.code_interpreter import python_code_interpreter

SYSTEM_PROMPT = prompts.CODER


def build_coder_agent(llm=None):
    return create_react_agent(
        llm or FallbackLLMWrapper(get_llm()),
        tools=[python_code_interpreter],
        prompt=agent_prompt(SYSTEM_PROMPT),
        name="coder_agent",
    )
