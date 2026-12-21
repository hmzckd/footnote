# Retrieval evaluation: no-instruction

- Label: no-instruction
- Date: 2026-12-21 11:50 UTC
- Footnote URL: http://127.0.0.1:8710
- Questions: 46
- Corpus files: 50

## Variants

| Variant | Recall@1 | Recall@5 | Recall@10 | MRR@10 | Right refusals | Wrong refusals | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| vector | 29% | 68% | 78% | 0.43 | 0 of 5 | 0 of 41 | 32 | 44 |
| hybrid | 46% | 88% | 100% | 0.63 | 0 of 5 | 0 of 41 | 33 | 47 |
| hybrid+rerank | 59% | 95% | 98% | 0.73 | 4 of 5 | 0 of 41 | 704 | 870 |

## Recall@5 by kind of question

| Variant | concept | identifier | number |
|---|---|---|---|
| vector | 69% | 86% | 40% |
| hybrid | 90% | 100% | 60% |
| hybrid+rerank | 93% | 100% | 100% |

## Thresholds

### Best rerank score (hybrid+rerank)

| Limit | Right refusals | Wrong refusals | Accuracy |
|---|---|---|---|
| 0.05 | 2 of 5 | 0 of 41 | 93% |
| 0.1 | 2 of 5 | 0 of 41 | 93% |
| 0.15 | 3 of 5 | 0 of 41 | 96% |
| **0.2** | 4 of 5 | 0 of 41 | 98% |
| 0.3 | 5 of 5 | 1 of 41 | 98% |
| 0.4 | 5 of 5 | 1 of 41 | 98% |
| 0.5 | 5 of 5 | 1 of 41 | 98% |
| 0.6 | 5 of 5 | 2 of 41 | 96% |
| 0.7 | 5 of 5 | 2 of 41 | 96% |

Best limit on this set: **0.2** (98% of decisions right, 4 of 5 right refusals, 0 of 41 wrong refusals).

### Closest vector distance (without the reranker)

| Limit | Right refusals | Wrong refusals | Accuracy |
|---|---|---|---|
| 0.3 | 3 of 5 | 7 of 41 | 80% |
| 0.35 | 1 of 5 | 2 of 41 | 87% |
| 0.4 | 1 of 5 | 1 of 41 | 89% |
| 0.45 | 1 of 5 | 0 of 41 | 91% |
| 0.5 | 0 of 5 | 0 of 41 | 89% |
| **0.55** | 0 of 5 | 0 of 41 | 89% |
| 0.6 | 0 of 5 | 0 of 41 | 89% |
| 0.65 | 0 of 5 | 0 of 41 | 89% |
| 0.7 | 0 of 5 | 0 of 41 | 89% |

Best limit on this set: **0.45** (91% of decisions right, 1 of 5 right refusals, 0 of 41 wrong refusals).

## Questions

| Question | Kind | Rank vector | Rank hybrid | Rank hybrid+rerank | Rerank | Distance |
|---|---|---|---|---|---|---|
| ledgerpay-01 | concept | 10 | 4 | 1 | 0.965 | 0.333 |
| ledgerpay-02 | concept | 1 | 1 | 1 | 0.992 | 0.253 |
| ledgerpay-03 | identifier | 5 | 1 | 1 | 0.994 | 0.304 |
| ledgerpay-04 | concept | 1 | 1 | 1 | 0.999 | 0.190 |
| ledgerpay-05 | concept | 4 | 3 | 1 | 0.986 | 0.212 |
| ledgerpay-06 | concept | 1 | 1 | 1 | 0.979 | 0.217 |
| ledgerpay-07 | concept | - | 2 | 1 | 0.994 | 0.252 |
| flashcart-01 | concept | - | 9 | 3 | 0.976 | 0.215 |
| flashcart-02 | concept | 1 | 1 | 1 | 0.999 | 0.266 |
| flashcart-03 | concept | 3 | 2 | 3 | 0.955 | 0.290 |
| flashcart-04 | concept | 3 | 2 | 1 | 0.974 | 0.265 |
| flashcart-05 | identifier | 1 | 1 | 1 | 0.968 | 0.195 |
| flashcart-06 | number | - | 6 | 2 | 0.908 | 0.272 |
| flashcart-07 | number | 8 | 4 | 2 | 0.982 | 0.305 |
| flashcart-08 | identifier | 1 | 2 | 1 | 0.985 | 0.208 |
| flagforge-01 | concept | - | 5 | 2 | 0.960 | 0.176 |
| flagforge-02 | concept | 3 | 1 | 1 | 0.997 | 0.193 |
| flagforge-03 | identifier | - | 5 | 2 | 0.965 | 0.251 |
| flagforge-04 | concept | 5 | 1 | 1 | 0.962 | 0.268 |
| flagforge-05 | concept | 4 | 1 | 1 | 0.894 | 0.307 |
| flagforge-06 | number | 5 | 1 | 1 | 0.997 | 0.340 |
| flagforge-07 | number | - | 7 | 1 | 0.958 | 0.259 |
| quorumkv-01 | concept | - | 8 | - | 0.877 | 0.258 |
| quorumkv-02 | concept | 1 | 1 | 2 | 0.982 | 0.207 |
| quorumkv-03 | concept | 3 | 1 | 1 | 0.832 | 0.299 |
| quorumkv-04 | concept | 2 | 1 | 1 | 0.978 | 0.278 |
| quorumkv-05 | concept | 5 | 3 | 1 | 0.984 | 0.271 |
| quorumkv-06 | concept | - | 3 | 1 | 0.558 | 0.370 |
| planboard-01 | concept | 7 | 2 | 2 | 0.870 | 0.264 |
| planboard-02 | concept | 2 | 4 | 3 | 0.964 | 0.191 |
| planboard-03 | number | 1 | 1 | 1 | 0.969 | 0.261 |
| planboard-04 | concept | 1 | 1 | 1 | 0.849 | 0.274 |
| planboard-05 | identifier | 3 | 5 | 4 | 0.901 | 0.338 |
| planboard-06 | concept | 2 | 1 | 2 | 0.852 | 0.189 |
| switchyard-01 | concept | 1 | 1 | 3 | 0.988 | 0.258 |
| switchyard-02 | concept | 5 | 6 | 3 | 0.971 | 0.397 |
| switchyard-03 | concept | 7 | 4 | 4 | 0.960 | 0.200 |
| switchyard-04 | identifier | 1 | 1 | 1 | 0.737 | 0.270 |
| switchyard-05 | concept | - | 2 | 7 | 0.299 | 0.417 |
| switchyard-06 | concept | 2 | 2 | 4 | 0.957 | 0.156 |
| switchyard-07 | identifier | 1 | 1 | 1 | 0.981 | 0.313 |
| unanswerable-01 | unanswerable | - | - | - | 0.027 | 0.333 |
| unanswerable-02 | unanswerable | - | - | - | 0.108 | 0.227 |
| unanswerable-03 | unanswerable | - | - | - | 0.008 | 0.321 |
| unanswerable-04 | unanswerable | - | - | - | 0.169 | 0.300 |
| unanswerable-05 | unanswerable | - | - | - | 0.233 | 0.317 |
