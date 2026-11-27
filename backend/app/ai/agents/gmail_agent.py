from langgraph.prebuilt import create_react_agent

from app.ai import prompts
from app.ai.llm import agent_prompt, get_llm
from app.ai.llm_wrapper import FallbackLLMWrapper
from app.ai.tools.gmail import draft_email, read_email_content, search_emails, send_email

SYSTEM_PROMPT = prompts.GMAIL


def build_gmail_agent(llm=None):
    return create_react_agent(
        llm or FallbackLLMWrapper(get_llm()),
        tools=[search_emails, read_email_content, draft_email, send_email],
        prompt=agent_prompt(SYSTEM_PROMPT),
        name="gmail_agent",
    )
