# Search eval (SPEC-P4.6)

Corpus: 705 generated files (75 text documents). Embeddings: off (keyword-only; meaning cases skipped).
Target: right file in the top 5 for >= 80% of scored cases -> **met**.

| Mode | Cases | hit@1 | hit@5 | MRR |
|---|---|---|---|---|
| files | 32 | 94% | 97% | 0.96 |
| content | 15 | 100% | 100% | 1.00 |
| overall | 47 | 96% | 98% | 0.97 |

Index time: file scan 0.05 s, content 10.82 s.

## Misses (not in the top 5)

- `f32` "statement" -> top: statement-review-v6.pdf, draft-statement-v4.pdf, Q4-statement-wayne.pdf, review-statement-v2.pdf, invoice-statement-v4.pdf

Skipped (need embeddings): m01, m02, m03, m04, m05.
