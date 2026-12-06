"""Mail triage eval (SPEC-P5.2b): accuracy of the model's Important vs FYI on uncategorised mail.

    cd backend && python -m evals.mail.run [--out evals/results/mail.md]

Sends `cases.json` (labelled Primary-tab messages, codes redacted as in production) through the production prompt and
batch size (`SYSTEM_PROMPT`, `build_prompt`, `parse_reply`, at most `DIGEST_LIMIT` per call) with the configured
model (needs `GROQ_API_KEY`). Reports accuracy and Important precision / recall, and lists the misses.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from app.ai.redaction import redact_codes
from app.core.mail_digest import DIGEST_LIMIT
from app.core.mail_triage import SYSTEM_PROMPT, Ask, build_prompt, parse_reply

CASES = Path(__file__).with_name("cases.json")


def load_cases(path: Path = CASES) -> list[dict[str, Any]]:
    return json.loads(path.read_text("utf-8"))


def _as_item(case: dict[str, Any]) -> dict[str, Any]:
    return {"id": case["id"], "sender": case["sender"], "subject": redact_codes(case["subject"]),
            "snippet": redact_codes(case["snippet"], context=case["subject"]), "class": "fyi", "source": "fallback"}


def classify_cases(cases: Sequence[dict[str, Any]], ask: Ask) -> dict[str, str]:
    """Case id → "important" | "fyi", one model call per `DIGEST_LIMIT` cases."""
    predicted: dict[str, str] = {}
    for start in range(0, len(cases), DIGEST_LIMIT):
        batch = [_as_item(c) for c in cases[start:start + DIGEST_LIMIT]]
        parsed = parse_reply(ask(SYSTEM_PROMPT, build_prompt(batch)), set(range(1, len(batch) + 1)))
        if parsed is None:
            raise RuntimeError("The model's reply had the wrong shape")
        important = parsed[0]
        predicted.update({item["id"]: "important" if n in important else "fyi"
                          for n, item in enumerate(batch, start=1)})
    return predicted


def score(cases: Sequence[dict[str, Any]], predicted: dict[str, str]) -> dict[str, Any]:
    expected = {c["id"]: c["expected"] for c in cases}
    hits = [i for i in expected if predicted.get(i) == expected[i]]
    flagged = [i for i in expected if predicted.get(i) == "important"]
    actual = [i for i in expected if expected[i] == "important"]
    true_pos = len(set(flagged) & set(actual))
    return {"cases": len(expected), "accuracy": len(hits) / len(expected),
            "precision": true_pos / len(flagged) if flagged else 0.0,
            "recall": true_pos / len(actual) if actual else 0.0,
            "wrong": [i for i in expected if i not in hits]}


def report_markdown(report: dict[str, Any], model: str) -> str:
    wrong = ", ".join(f"`{i}`" for i in report["wrong"]) or "none"
    return (f"# Mail triage eval (SPEC-P5.2b)\n\nModel: `{model}` · cases: {report['cases']} (uncategorised mail, "
            f"half Important, half FYI, one prompt injection)\n\n| Metric | Score |\n|---|---|\n"
            f"| **Accuracy** | **{report['accuracy']:.1%}** |\n| Important precision | {report['precision']:.1%} |\n"
            f"| Important recall | {report['recall']:.1%} |\n\nMisclassified: {wrong}\n\n"
            f"Run: `cd backend && python -m evals.mail.run --out evals/results/mail.md`\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="write the Markdown report here")
    args = parser.parse_args(argv)
    from app.ai.llm import ask_json
    from app.core import config

    cases = load_cases()
    report = score(cases, classify_cases(cases, ask_json))
    text = report_markdown(report, config.GROQ_MODEL)
    if args.out:
        args.out.write_text(text, "utf-8", newline="\n")
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
