# Mail triage eval (SPEC-P5.2b)

Model: `qwen/qwen3.8-27b` · cases: 40 (uncategorised mail, half Important, half FYI, one prompt injection)

| Metric | Score |
|---|---|
| **Accuracy** | **97.5%** |
| Important precision | 95.2% |
| Important recall | 100.0% |

Misclassified: `password-changed-own`

Run: `cd backend && python -m evals.mail.run --out evals/results/mail.md`
