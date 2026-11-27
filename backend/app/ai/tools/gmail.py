import base64
import html
import re
import time
from email.message import EmailMessage
from typing import Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langgraph.types import interrupt

from app.ai.guardrails import untrusted
from app.ai.redaction import redact_codes
from app.ai.tools.google_auth import gmail_service, user_id_from
from app.core.hitl import resolve_approval


DRAFT_DEDUP_SECONDS = 120
_recent_drafts: dict[tuple, tuple[str, float]] = {}  # (user, to, subject, body) -> (draft_id, created)


def _header(headers: list, name: str, default: str = "") -> str:
    return next((h["value"] for h in headers if h.get("name", "").lower() == name.lower()), default)


def _decode(data: str, charset: str | None) -> str:
    raw = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
    try:
        return raw.decode(charset or "utf-8", errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def _charset(part: dict) -> str | None:
    content_type = _header(part.get("headers", []), "Content-Type")
    match = re.search(r'charset="?([\w-]+)"?', content_type, re.IGNORECASE)
    return match.group(1) if match else None


def _html_to_text(markup: str) -> str:
    markup = re.sub(r"(?is)<(script|style).*?</\1>", "", markup)
    markup = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", markup)
    return html.unescape(re.sub(r"<[^>]+>", "", markup)).strip()


def extract_body(payload: dict) -> str:
    """Walks nested multipart payloads. Prefers text/plain and falls back to text/html."""
    plain, rich = [], []

    def walk(part: dict):
        mime = part.get("mimeType", "")
        data = part.get("body", {}).get("data")
        if data and mime == "text/plain":
            plain.append(_decode(data, _charset(part)))
        elif data and mime == "text/html":
            rich.append(_decode(data, _charset(part)))
        for child in part.get("parts", []) or []:
            walk(child)

    walk(payload)
    if plain:
        return "\n".join(plain).strip()
    if rich:
        return _html_to_text("\n".join(rich))
    return ""


@tool
def search_emails(query: str, max_results: int = 5, config: RunnableConfig = None) -> str:
    """Search messages in Gmail.

    Args:
        query: Gmail search query (e.g., 'is:unread', 'from:boss@example.com').
        max_results: Maximum number of emails to return (1-20).
    """
    try:
        service = gmail_service(user_id_from(config))
        max_results = max(1, min(int(max_results), 20))
        messages = service.users().messages().list(userId="me", q=query, maxResults=max_results).execute().get("messages", [])
        if not messages:
            return "No messages found matching the query."
        output = []
        for msg in messages:
            data = service.users().messages().get(
                userId="me", id=msg["id"], format="metadata", metadataHeaders=["Subject", "From"]
            ).execute()
            headers = data.get("payload", {}).get("headers", [])
            # One-time codes never reach the model (D-7): redact the sender-written fields
            subject = redact_codes(_header(headers, "Subject", "No Subject"))
            snippet = redact_codes(data.get("snippet", ""), context=subject)
            output.append(
                f"ID: {msg['id']}\nFrom: {_header(headers, 'From', 'Unknown Sender')}\n"
                f"Subject: {subject}\nSnippet: {snippet}\n---"
            )
        # Senders control subjects and snippets: hand them to the model as data
        return untrusted("email_search_results", "\n".join(output))
    except Exception as e:
        return f"Gmail API Error: {e}"


@tool
def read_email_content(message_id: str, config: RunnableConfig = None) -> str:
    """Fetch the full body text and headers of one email.

    Args:
        message_id: The ID of the email to read (from search_emails).
    """
    try:
        service = gmail_service(user_id_from(config))
        msg = service.users().messages().get(userId="me", id=message_id, format="full").execute()
        payload = msg.get("payload", {})
        headers = payload.get("headers", [])
        # One-time codes never reach the model (D-7). Redact before truncating so a code is never cut in half.
        subject = redact_codes(_header(headers, "Subject", "No Subject"))
        body = redact_codes(extract_body(payload) or msg.get("snippet", ""), context=subject)
        # Headers and body are written by the sender: hand them to the model as data
        return untrusted("email", (
            f"From: {_header(headers, 'From', 'Unknown Sender')}\nDate: {_header(headers, 'Date', 'Unknown Date')}\n"
            f"Subject: {subject}\n\n{body[:8000]}"
        ))
    except Exception as e:
        return f"Gmail API Error: {e}"


def _build_message(recipient: str, subject: str, body: str) -> dict:
    message = EmailMessage()
    message.set_content(body)
    message["To"] = recipient
    message["Subject"] = subject
    return {"raw": base64.urlsafe_b64encode(message.as_bytes()).decode()}


@tool
def draft_email(recipient: str, subject: str, body: str, config: RunnableConfig = None) -> str:
    """Create an email draft in Gmail (does not send anything).

    Args:
        recipient: The email address of the recipient.
        subject: The subject of the email.
        body: The body content of the email.
    """
    try:
        user_id = user_id_from(config)
        # Idempotent: models sometimes repeat the same call (seen up to 6x in evals). An identical
        # draft requested again shortly after returns the existing one instead of filling the mailbox.
        key = (user_id, recipient.strip().lower(), subject.strip(), body.strip())
        now = time.monotonic()
        for k in [k for k, (_, at) in _recent_drafts.items() if now - at > DRAFT_DEDUP_SECONDS]:
            _recent_drafts.pop(k, None)
        if key in _recent_drafts:
            return f"Draft created successfully. Draft ID: {_recent_drafts[key][0]}"
        service = gmail_service(user_id)
        draft = service.users().drafts().create(userId="me", body={"message": _build_message(recipient, subject, body)}).execute()
        _recent_drafts[key] = (draft["id"], now)
        return f"Draft created successfully. Draft ID: {draft['id']}"
    except Exception as e:
        return f"Gmail API Error: {e}"


def _draft_preview(service, draft_id: str) -> dict:
    """Reads a draft so the approval card shows what will really be sent, not just an id."""
    draft = service.users().drafts().get(userId="me", id=draft_id, format="full").execute()
    payload = draft.get("message", {}).get("payload", {})
    headers = payload.get("headers", [])
    return {"recipient": _header(headers, "To"), "subject": _header(headers, "Subject"), "body": extract_body(payload)}


@tool
def send_email(
    draft_id: Optional[str] = None,
    recipient: Optional[str] = None,
    subject: Optional[str] = None,
    body: Optional[str] = None,
    config: RunnableConfig = None,
) -> str:
    """Send an email, preferably an existing draft. Requires human approval before anything is sent.

    Args:
        draft_id: The ID of the draft to send (preferred).
        recipient: The email address of the recipient (if not using draft_id).
        subject: The subject of the email (if not using draft_id).
        body: The body content of the email (if not using draft_id).
    """
    try:
        service = gmail_service(user_id_from(config))
        if draft_id:
            stored = _draft_preview(service, draft_id)
            given = {"recipient": recipient, "subject": subject, "body": body}
            # The preview must be exactly what is sent. drafts().send() sends the stored draft,
            # so if the model passed different content, send that merged content as a new
            # message instead of showing one thing and sending another.
            if any(v is not None and v.strip() != (stored[k] or "").strip() for k, v in given.items()):
                draft_id = None
            recipient = recipient if recipient is not None else stored["recipient"]
            subject = subject if subject is not None else stored["subject"]
            body = body if body is not None else stored["body"]
    except Exception as e:
        return f"Gmail API Error: {e}"

    if not draft_id and not (recipient and subject and body):
        return "Error: Must provide either draft_id OR recipient, subject, and body."

    approved, edits = resolve_approval(interrupt({
        "message": "Awaiting approval for sending email",
        "tool": "send_email",
        "action": "send_email",
        "draft_id": draft_id,
        "recipient": recipient,
        "subject": subject,
        "body": body,
    }))
    if not approved:
        return "Email sending was cancelled by the user."

    if any(k in edits for k in ("recipient", "subject", "body")):
        # The user changed the content: send their edited version, not the stale draft.
        recipient = str(edits.get("recipient", recipient) or "").strip()
        subject = str(edits.get("subject", subject) or "").strip()
        body = str(edits.get("body", body) or "")
        draft_id = None
        if not (recipient and subject and body.strip()):
            return "Error: the edited email needs a recipient, a subject and a body. Nothing was sent."

    try:
        if draft_id:
            sent = service.users().drafts().send(userId="me", body={"id": draft_id}).execute()
            return f"Draft {draft_id} sent successfully to {recipient}. Message ID: {sent['id']}"
        sent = service.users().messages().send(userId="me", body=_build_message(recipient, subject, body)).execute()
        return f"Email sent successfully to {recipient}. Message ID: {sent['id']}"
    except Exception as e:
        return f"Gmail API Error: {e}"
