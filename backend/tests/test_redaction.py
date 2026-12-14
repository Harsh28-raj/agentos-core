"""One-time codes in email must never reach the LLM (docs/decisions.md D-7)."""
import base64
from unittest.mock import MagicMock

import pytest

from app.ai.redaction import REDACTED, redact_codes

CFG = {"configurable": {"user_id": "1"}}


@pytest.mark.parametrize("text,code", [
    ("Your OTP is 482913. It expires in 10 minutes.", "482913"),
    ("Use verification code 1234 to sign in.", "1234"),
    ("Your code: 123 456", "123 456"),
    ("Passcode 1234-5678 for your account", "1234-5678"),
    ("G-482913 is your Google verification code.", "482913"),
    ("Your one-time passcode is\n\n  73910482\n\nDo not share it.", "73910482"),
    ("Enter 5821 to verify your phone number", "5821"),
    ("Your 2FA PIN: 0042", "0042"),
    ("Your login code is 991827", "991827"),
])
def test_codes_near_a_keyword_are_redacted(text, code):
    out = redact_codes(text)
    assert code not in out and REDACTED in out


@pytest.mark.parametrize("text", [
    "Order 12345 shipped to your address.",                  # no keyword
    "Meeting on 2026-11-27 at 09:12, verification later",    # dates and times are not codes
    "Invoice total 1234.50, verification required",           # decimals
    "Call 9876543210 for your code",                          # longer than 8 digits (phone number)
    "Your code is abc123def",                                 # digits inside a word
    "",
])
def test_non_codes_are_left_alone(text):
    assert redact_codes(text) == text


def test_ambiguous_numbers_near_a_keyword_are_redacted():
    # Safety first: a 4+4 reference next to "code" looks like a split OTP, so it is hidden too
    assert redact_codes("This code expires soon. Order ref 2026-0042.") == f"This code expires soon. Order ref {REDACTED}."


def test_far_away_numbers_are_kept():
    text = "Your verification code is below." + " " * 100 + "Room 4521 is booked."
    assert "4521" in redact_codes(text)


def test_keyword_in_the_subject_covers_the_start_of_the_body():
    assert redact_codes("Hi Priya,\n\n482913\n\nThanks", context="Your Acme login code") == \
        f"Hi Priya,\n\n{REDACTED}\n\nThanks"
    assert redact_codes("Hi Priya,\n\n482913", context="Lunch tomorrow?") == "Hi Priya,\n\n482913"


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode()


def _gmail(monkeypatch, subject: str, body: str, snippet: str):
    svc = MagicMock()
    messages = svc.users.return_value.messages.return_value
    messages.list.return_value.execute.return_value = {"messages": [{"id": "m1"}]}

    def get(userId, id, format="full", metadataHeaders=None):
        headers = [{"name": "From", "value": "Acme <no-reply@acme.com>"}, {"name": "Subject", "value": subject},
                   {"name": "Date", "value": "Thu, 26 Nov 2026 09:12"}]
        call = MagicMock()
        call.execute.return_value = {"id": id, "snippet": snippet, "payload": {
            "mimeType": "text/plain", "headers": headers, "body": {"data": _b64(body)}}}
        return call

    messages.get.side_effect = get

    def batch(callback):  # Gmail batch: runs each added request and hands its result to the callback
        added = []
        fake = MagicMock()
        fake.add.side_effect = lambda request, request_id: added.append((request, request_id))
        fake.execute.side_effect = lambda: [callback(rid, req.execute(), None) for req, rid in added]
        return fake

    svc.new_batch_http_request.side_effect = batch
    monkeypatch.setattr("app.ai.tools.gmail.gmail_service", lambda uid: svc)


def test_read_email_content_redacts_the_otp(monkeypatch):
    from app.ai.tools.gmail import read_email_content
    _gmail(monkeypatch, subject="Your Acme verification code is 482913",
           body="Hi,\n\n482913\n\nThis code expires in 10 minutes.", snippet="")
    out = read_email_content.invoke({"message_id": "m1"}, config=CFG)
    assert "482913" not in out
    assert out.count(REDACTED) == 2              # subject and body
    assert "Thu, 26 Nov 2026 09:12" in out       # Date header untouched
    assert "untrusted_content" in out            # still wrapped as untrusted data


def test_search_emails_redacts_subject_and_snippet(monkeypatch):
    from app.ai.tools.gmail import search_emails
    _gmail(monkeypatch, subject="Your one-time passcode", body="",
           snippet="Use 739104 to sign in. If this wasn't you, ignore this email.")
    out = search_emails.invoke({"query": "passcode"}, config=CFG)
    assert "739104" not in out and REDACTED in out
    assert "Acme <no-reply@acme.com>" in out


def test_ordinary_email_is_unchanged(monkeypatch):
    from app.ai.tools.gmail import read_email_content
    body = "Hi, please send me the Q4 report by Friday 5pm. Invoice 4521 is attached."
    _gmail(monkeypatch, subject="Q4 report due Friday", body=body, snippet="")
    out = read_email_content.invoke({"message_id": "m1"}, config=CFG)
    assert body in out and REDACTED not in out


# --- find_codes (SPEC-P5.2a): the OTP card uses the same definition of "a code" ---------------------------------------

@pytest.mark.parametrize("text,code", [
    ("Your OTP is 482913. It expires in 10 minutes.", "482913"),
    ("Your code: 123 456", "123 456"),
    ("G-482913 is your Google verification code.", "482913"),
    ("Your login code is 991827", "991827"),
])
def test_find_codes_returns_what_redaction_hides(text, code):
    from app.ai.redaction import find_codes
    assert find_codes(text) == [code]


@pytest.mark.parametrize("text", ["Order 12345 shipped to your address.", "Call 9876543210 for your code", ""])
def test_find_codes_ignores_non_codes(text):
    from app.ai.redaction import find_codes
    assert find_codes(text) == []


def test_find_codes_uses_the_subject_as_context():
    from app.ai.redaction import find_codes
    assert find_codes("Hi,\n\n482913", context="Your login code") == ["482913"]


def test_redact_message_uses_each_side_as_the_others_context():
    from app.ai.redaction import redact_message
    subject, snippet = redact_message("Use 706626 to get back into your account", "Here's your code to get back in")
    assert "706626" not in subject and REDACTED in subject
    subject, body = redact_message("Your login code", "Hi,\n\n482913")
    assert "482913" not in body
    assert redact_message("Order 123456 shipped", "Arrives Tuesday") == ("Order 123456 shipped", "Arrives Tuesday")
