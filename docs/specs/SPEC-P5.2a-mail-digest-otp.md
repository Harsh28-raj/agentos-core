# SPEC-P5.2a: Mail digest (rule-based classes) + OTP card + `mail` built-in

**Step:** P5.2a (P5.2 split: the LLM part, Important vs FYI for uncategorised mail, the written summary and the
accuracy number, is P5.2b) · **Status:** done · **FINAL_PLAN:** §2 Mail, §6.4, §8 (OTPs never in LLM
context, logs or traces) · **Needs:** P5.1b, P5.4b (host API, D-48)

## Goal
"What came in during the last day, and what matters?" plus the newest login code, without codes ever reaching the
model. A desktop Mail panel shows an OTP card (UI only, hides itself) and the past day's mail by class; the `mail`
built-in gives the agent the same digest with codes redacted.

## Non-goals
- LLM classification and the written summary (P5.2b); Watches (P5.3); reading full bodies (snippets only).

## Design
- `app/ai/redaction.py`: `find_codes(text, context="") -> list[str]` using the same patterns as `redact_codes`
  (one definition of "a code").
- `app/core/mail_digest.py` (no FastAPI, no config import):
  - `MailMessage(id, sender, subject, snippet, received, labels)`; `parse_message(gmail metadata message)`.
  - `classify(labels) -> "important" | "fyi" | "promo" | "spam"`: `SPAM` → spam; `CATEGORY_PROMOTIONS` → promo;
    `IMPORTANT` or `STARRED` → important; everything else (`CATEGORY_SOCIAL/UPDATES/FORUMS/PERSONAL`, none) → fyi.
  - `MailDigest(fetch, clock).digest(user_id, hours=24)` → `{hours, total, counts: {important, fyi, promo, spam},
    messages: [{id, sender, subject, snippet, received, class}]}` (newest first, at most 50; subject and snippet run
    through `redact_codes`, the subject as context for the snippet); spam is counted, not listed.
  - `.codes(user_id, minutes=15)` → `[{message_id, sender, code, received, expires_at}]` from messages of the last
    `minutes` with a code keyword (newest first, at most 3; `expires_at` = received + 10 min for the card).
  - `gmail_fetch(user_id, query, limit)`: `messages.list(q)` then `messages.get(format="metadata",
    metadataHeaders=[From, Subject])`.
- `app/routers/mail.py`: `GET /api/v1/mail/digest?hours=1..72` (user-scoped, both modes; not connected →
  `connected: false`; Google error → 502 without details). `GET /api/v1/mail/codes` (**desktop only**, UI only,
  `Cache-Control: no-store`; never logged; not an agent tool).
- Host API (D-48): `GET /api/v1/ext-host/gmail/digest?hours=` (permission `gmail`) → the redacted digest. No codes
  endpoint for extensions.
- `extensions/mail` (core runtime, `permissions: ["gmail"]`, read-only `mail_digest(hours=24)`), same client
  pattern as `calendar` (shared `HostClient` moved to `app/extensions/host_client.py`).
- Desktop `features/mail/`: OTP card on top (polls `codes` every 15 s while open; each code with Copy; a code
  disappears at `expires_at`), then counts and the Important / FYI / Promo lists.

## Security / privacy
Codes leave the core only through `/mail/codes` to the signed-in desktop user; not logged, no-store, not in any tool
output (the gateway's output filter also redacts). The digest holds sender, subject and snippet only, redacted.
Nothing is stored. Email text is untrusted data (the tool doc says so).

## Tests
find_codes (same cases as redaction: found / ignored); parse; classify each label case; digest: counts, order,
spam not listed, codes redacted in subject and snippet, limit; codes: window, keyword needed, expiry, limit; API:
digest connected / not connected / 502 / hours validated; codes desktop only, no-store; host API gmail permission
(403 without); extension tool via fake transport; no config import; panel: OTP card shows + copies + hides at
expiry, digest lists, not connected.

## Acceptance criteria
- [x] Past-day digest by class through API, panel and the `mail` tool, codes redacted everywhere the LLM can see.
- [x] The newest login code appears on the OTP card only, and disappears after 10 minutes.

## Results
- Backend: 62 passed together (`tests/test_mail_digest.py` 18, the new `find_codes` cases in `tests/test_redaction.py`,
  `tests/test_extension_host_api.py`, and the core-runtime "no config import" guard, which now covers `mail_ext`).
- Desktop: `features/mail/` 5 tests (digest by class + spam only counted, not connected, OTP card Copy, hides at
  `expires_at`, an already expired code never shows); api-client 13 tests. `desktop check` + `api-client check` green.
- The OTP card's codes stay out of the query cache once the panel closes (`gcTime 0`); its timer fires at the next
  expiry instead of ticking every second.
- Not yet run against a real mailbox (owner action: connect Google, open Mail).
