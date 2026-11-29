from langchain.agents import create_agent

from app.ai import prompts
from app.ai.llm import AgentContext, get_worker_llm
from app.ai.tools.code_interpreter import python_code_interpreter

SYSTEM_PROMPT = prompts.CODER


def build_coder_agent(llm=None):
    return create_agent(
        llm or get_worker_llm(),
        tools=[python_code_interpreter],
        middleware=[AgentContext(SYSTEM_PROMPT)],
        name="coder_agent",
    )
