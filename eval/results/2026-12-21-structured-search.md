# Retrieval evaluation: structured

- Label: structured
- Date: 2026-12-21 11:48 UTC
- Footnote URL: http://127.0.0.1:8710
- Questions: 46
- Corpus files: 50

## Variants

| Variant | Recall@1 | Recall@5 | Recall@10 | MRR@10 | Right refusals | Wrong refusals | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| vector | 12% | 34% | 59% | 0.23 | 0 of 5 | 0 of 41 | 35 | 45 |
| text | 59% | 98% | 100% | 0.72 | 5 of 5 | 41 of 41 | 42 | 129 |
| hybrid | 27% | 76% | 93% | 0.45 | 0 of 5 | 0 of 41 | 71 | 158 |
| hybrid+rerank | 59% | 95% | 98% | 0.73 | 4 of 5 | 0 of 41 | 769 | 941 |

## Recall@5 by kind of question

| Variant | concept | identifier | number |
|---|---|---|---|
| vector | 34% | 43% | 20% |
| text | 100% | 86% | 100% |
| hybrid | 76% | 86% | 60% |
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
| 0.3 | 2 of 5 | 7 of 41 | 78% |
| 0.35 | 0 of 5 | 2 of 41 | 85% |
| 0.4 | 0 of 5 | 0 of 41 | 89% |
| 0.45 | 0 of 5 | 0 of 41 | 89% |
| 0.5 | 0 of 5 | 0 of 41 | 89% |
| **0.55** | 0 of 5 | 0 of 41 | 89% |
| 0.6 | 0 of 5 | 0 of 41 | 89% |
| 0.65 | 0 of 5 | 0 of 41 | 89% |
| 0.7 | 0 of 5 | 0 of 41 | 89% |

Best limit on this set: **0.4** (89% of decisions right, 0 of 5 right refusals, 0 of 41 wrong refusals).

## Questions

| Question | Kind | Rank vector | Rank text | Rank hybrid | Rank hybrid+rerank | Rerank | Distance |
|---|---|---|---|---|---|---|---|
| ledgerpay-01 | concept | - | 1 | 9 | 1 | 0.965 | 0.199 |
| ledgerpay-02 | concept | 9 | 1 | 3 | 1 | 0.992 | 0.145 |
| ledgerpay-03 | identifier | 9 | 1 | 3 | 1 | 0.994 | 0.275 |
| ledgerpay-04 | concept | 7 | 1 | 2 | 1 | 0.999 | 0.195 |
| ledgerpay-05 | concept | 10 | 1 | 3 | 1 | 0.987 | 0.150 |
| ledgerpay-06 | concept | 1 | 3 | 1 | 1 | 0.979 | 0.161 |
| ledgerpay-07 | concept | - | 2 | 5 | 1 | 0.994 | 0.237 |
| flashcart-01 | concept | - | 1 | - | 3 | 0.976 | 0.166 |
| flashcart-02 | concept | 4 | 1 | 1 | 1 | 0.999 | 0.306 |
| flashcart-03 | concept | - | 3 | 6 | 3 | 0.955 | 0.265 |
| flashcart-04 | concept | 5 | 3 | 4 | 1 | 0.974 | 0.276 |
| flashcart-05 | identifier | 1 | 1 | 1 | 1 | 0.968 | 0.200 |
| flashcart-06 | number | - | 3 | - | 2 | 0.907 | 0.308 |
| flashcart-07 | number | - | 1 | 4 | 2 | 0.982 | 0.245 |
| flashcart-08 | identifier | 3 | 1 | 3 | 1 | 0.985 | 0.256 |
| flagforge-01 | concept | - | 3 | 9 | 2 | 0.960 | 0.203 |
| flagforge-02 | concept | 7 | 3 | 1 | 1 | 0.997 | 0.180 |
| flagforge-03 | identifier | - | 1 | 5 | 2 | 0.965 | 0.232 |
| flagforge-04 | concept | - | 1 | 2 | 1 | 0.962 | 0.234 |
| flagforge-05 | concept | - | 1 | 4 | 1 | 0.894 | 0.311 |
| flagforge-06 | number | 9 | 1 | 2 | 1 | 0.997 | 0.334 |
| flagforge-07 | number | - | 4 | - | 1 | 0.958 | 0.194 |
| quorumkv-01 | concept | - | 5 | 9 | - | 0.877 | 0.234 |
| quorumkv-02 | concept | 4 | 1 | 1 | 2 | 0.983 | 0.254 |
| quorumkv-03 | concept | 10 | 1 | 3 | 1 | 0.832 | 0.325 |
| quorumkv-04 | concept | 2 | 1 | 1 | 1 | 0.978 | 0.281 |
| quorumkv-05 | concept | 7 | 5 | 3 | 1 | 0.984 | 0.270 |
| quorumkv-06 | concept | - | 2 | 4 | 1 | 0.561 | 0.346 |
| planboard-01 | concept | - | 1 | 3 | 2 | 0.871 | 0.234 |
| planboard-02 | concept | 2 | 4 | 5 | 4 | 0.964 | 0.217 |
| planboard-03 | number | 1 | 1 | 1 | 1 | 0.969 | 0.304 |
| planboard-04 | concept | 4 | 3 | 2 | 1 | 0.847 | 0.310 |
| planboard-05 | identifier | 10 | 10 | 7 | 4 | 0.901 | 0.283 |
| planboard-06 | concept | 3 | 2 | 1 | 2 | 0.852 | 0.166 |
| switchyard-01 | concept | 1 | 1 | 1 | 3 | 0.988 | 0.334 |
| switchyard-02 | concept | 7 | 1 | 7 | 3 | 0.971 | 0.425 |
| switchyard-03 | concept | - | 3 | 4 | 4 | 0.960 | 0.273 |
| switchyard-04 | identifier | 1 | 5 | 1 | 1 | 0.739 | 0.289 |
| switchyard-05 | concept | - | 1 | 9 | 7 | 0.298 | 0.353 |
| switchyard-06 | concept | 2 | 1 | 3 | 4 | 0.957 | 0.205 |
| switchyard-07 | identifier | - | 1 | 1 | 1 | 0.981 | 0.398 |
| unanswerable-01 | unanswerable | - | - | - | - | 0.027 | 0.260 |
| unanswerable-02 | unanswerable | - | - | - | - | 0.108 | 0.164 |
| unanswerable-03 | unanswerable | - | - | - | - | 0.008 | 0.210 |
| unanswerable-04 | unanswerable | - | - | - | - | 0.169 | 0.304 |
| unanswerable-05 | unanswerable | - | - | - | - | 0.232 | 0.309 |
