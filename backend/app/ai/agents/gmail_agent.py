from langchain.agents import create_agent

from app.ai import prompts
from app.ai.llm import AgentContext, get_worker_llm
from app.ai.tools.gmail import draft_email, get_my_email_address, read_email_content, search_emails, send_email

SYSTEM_PROMPT = prompts.GMAIL


def build_gmail_agent(llm=None):
    return create_agent(
        llm or get_worker_llm(),
        tools=[search_emails, read_email_content, get_my_email_address, draft_email, send_email],
        middleware=[AgentContext(SYSTEM_PROMPT)],
        name="gmail_agent",
    )
