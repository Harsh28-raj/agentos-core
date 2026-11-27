"""Removes one-time codes (OTPs, verification codes) from text before it reaches an LLM.

A code is a 4-8 digit number (or a 3+3 / 4+4 split such as "123 456" or "1234-5678", or a letter prefix such
as Google's "G-482913") that has a keyword such as OTP, code, verification or passcode within KEYWORD_WINDOW
characters. Dates, times, decimals and digits inside longer numbers are never matched. When unsure, it
redacts: hiding a postcode by mistake is harmless, leaking a login code is not.

Redact sender-written fields one at a time (subject, snippet, body) and leave headers such as Date alone,
so a year next to "Subject: Your verification code" is not mistaken for a code.
"""
import re

REDACTED = "[REDACTED_CODE]"
KEYWORD_WINDOW = 60  # characters between the keyword and the code, either side

_CODE = re.compile(
    r"(?<![\w.,])(?<!\d-)"                       # not inside a word, number, date or decimal ("G-482913" is fine)
    r"(?:\d{3}[ -]\d{3}|\d{4}[ -]\d{4}|\d{4,8})"
    r"(?![\w-]|[.,]\d)"                          # not followed by more digits/letters, a date part or decimals
)
_KEYWORD = re.compile(
    r"\b(?:otp|one[- ]time|pass ?codes?|verification|verify|verifying|security codes?|codes?"
    r"|pin|2fa|two[- ]factor|authenticat\w*|log[- ]?in|sign[- ]?in)\b",
    re.IGNORECASE,
)


def has_code_keyword(text: str) -> bool:
    return bool(text) and bool(_KEYWORD.search(text))


def redact_codes(text: str, context: str = "") -> str:
    """Returns `text` with every OTP-like code near a keyword replaced by [REDACTED_CODE].

    `context` is related text (e.g. the subject when redacting a body): a keyword there counts as if it
    stood at the start of `text`, so "Subject: Your login code" + body "Hi,\\n\\n482913" is still caught.
    """
    if not text:
        return text
    keywords = [m.span() for m in _KEYWORD.finditer(text)]
    if has_code_keyword(context):
        keywords.append((0, 0))
    if not keywords:
        return text

    def near_keyword(start: int, end: int) -> bool:
        return any(k_end >= start - KEYWORD_WINDOW and k_start <= end + KEYWORD_WINDOW for k_start, k_end in keywords)

    return _CODE.sub(lambda m: REDACTED if near_keyword(*m.span()) else m.group(0), text)
