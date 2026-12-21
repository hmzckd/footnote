# Retrieval evaluation: fixed

- Label: fixed
- Date: 2026-12-21 11:49 UTC
- Footnote URL: http://127.0.0.1:8710
- Questions: 46
- Corpus files: 50

## Variants

| Variant | Recall@1 | Recall@5 | Recall@10 | MRR@10 | Right refusals | Wrong refusals | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| vector | 10% | 44% | 66% | 0.25 | 0 of 5 | 0 of 41 | 34 | 43 |
| text | 44% | 76% | 78% | 0.58 | 5 of 5 | 41 of 41 | 33 | 112 |
| hybrid | 24% | 68% | 78% | 0.43 | 0 of 5 | 0 of 41 | 63 | 139 |
| hybrid+rerank | 39% | 71% | 78% | 0.53 | 3 of 5 | 0 of 41 | 1,047 | 1,137 |

## Recall@5 by kind of question

| Variant | concept | identifier | number |
|---|---|---|---|
| vector | 45% | 57% | 20% |
| text | 79% | 71% | 60% |
| hybrid | 72% | 71% | 40% |
| hybrid+rerank | 72% | 71% | 60% |

## Thresholds

### Best rerank score (hybrid+rerank)

| Limit | Right refusals | Wrong refusals | Accuracy |
|---|---|---|---|
| 0.05 | 1 of 5 | 0 of 41 | 91% |
| 0.1 | 2 of 5 | 0 of 41 | 93% |
| 0.15 | 2 of 5 | 0 of 41 | 93% |
| **0.2** | 3 of 5 | 0 of 41 | 96% |
| 0.3 | 4 of 5 | 1 of 41 | 96% |
| 0.4 | 4 of 5 | 2 of 41 | 93% |
| 0.5 | 5 of 5 | 2 of 41 | 96% |
| 0.6 | 5 of 5 | 2 of 41 | 96% |
| 0.7 | 5 of 5 | 3 of 41 | 93% |

Best limit on this set: **0.2** (96% of decisions right, 3 of 5 right refusals, 0 of 41 wrong refusals).

### Closest vector distance (without the reranker)

| Limit | Right refusals | Wrong refusals | Accuracy |
|---|---|---|---|
| 0.3 | 3 of 5 | 12 of 41 | 70% |
| 0.35 | 2 of 5 | 6 of 41 | 80% |
| 0.4 | 0 of 5 | 4 of 41 | 80% |
| 0.45 | 0 of 5 | 2 of 41 | 85% |
| 0.5 | 0 of 5 | 0 of 41 | 89% |
| **0.55** | 0 of 5 | 0 of 41 | 89% |
| 0.6 | 0 of 5 | 0 of 41 | 89% |
| 0.65 | 0 of 5 | 0 of 41 | 89% |
| 0.7 | 0 of 5 | 0 of 41 | 89% |

Best limit on this set: **0.5** (89% of decisions right, 0 of 5 right refusals, 0 of 41 wrong refusals).

## Questions

| Question | Kind | Rank vector | Rank text | Rank hybrid | Rank hybrid+rerank | Rerank | Distance |
|---|---|---|---|---|---|---|---|
| ledgerpay-01 | concept | 6 | 2 | 4 | 1 | 0.979 | 0.202 |
| ledgerpay-02 | concept | 3 | 2 | 2 | 1 | 0.996 | 0.203 |
| ledgerpay-03 | identifier | 5 | 1 | 2 | 1 | 0.994 | 0.276 |
| ledgerpay-04 | concept | 1 | 1 | 1 | 1 | 0.999 | 0.207 |
| ledgerpay-05 | concept | 2 | 1 | 1 | 1 | 0.987 | 0.269 |
| ledgerpay-06 | concept | - | - | - | - | 0.894 | 0.310 |
| ledgerpay-07 | concept | - | - | - | - | 0.977 | 0.246 |
| flashcart-01 | concept | - | 1 | 5 | 3 | 0.975 | 0.235 |
| flashcart-02 | concept | 1 | 1 | 1 | 1 | 0.999 | 0.270 |
| flashcart-03 | concept | - | 5 | 8 | 3 | 0.956 | 0.249 |
| flashcart-04 | concept | 4 | 1 | 1 | 1 | 0.977 | 0.224 |
| flashcart-05 | identifier | 1 | 1 | 1 | 1 | 0.984 | 0.247 |
| flashcart-06 | number | - | 5 | 9 | 3 | 0.945 | 0.298 |
| flashcart-07 | number | - | 2 | 4 | 2 | 0.981 | 0.278 |
| flashcart-08 | identifier | 4 | 2 | 2 | 2 | 0.961 | 0.223 |
| flagforge-01 | concept | 7 | 3 | 5 | 1 | 0.963 | 0.239 |
| flagforge-02 | concept | 2 | 2 | 1 | 1 | 0.996 | 0.245 |
| flagforge-03 | identifier | 6 | 1 | 2 | 2 | 0.941 | 0.265 |
| flagforge-04 | concept | 4 | 1 | 2 | 1 | 0.971 | 0.303 |
| flagforge-05 | concept | 4 | 1 | 3 | 1 | 0.921 | 0.220 |
| flagforge-06 | number | - | - | - | - | 0.991 | 0.312 |
| flagforge-07 | number | - | - | - | - | 0.774 | 0.332 |
| quorumkv-01 | concept | 9 | 9 | 7 | 6 | 0.897 | 0.275 |
| quorumkv-02 | concept | 9 | 2 | 3 | 2 | 0.955 | 0.280 |
| quorumkv-03 | concept | 3 | 1 | 2 | 2 | 0.804 | 0.301 |
| quorumkv-04 | concept | - | - | - | - | 0.830 | 0.435 |
| quorumkv-05 | concept | - | - | - | - | 0.964 | 0.312 |
| quorumkv-06 | concept | - | - | - | - | 0.330 | 0.401 |
| planboard-01 | concept | 3 | 1 | 3 | 2 | 0.801 | 0.267 |
| planboard-02 | concept | 2 | 1 | 1 | 1 | 0.976 | 0.225 |
| planboard-03 | number | 1 | 2 | 1 | 1 | 0.975 | 0.285 |
| planboard-04 | concept | 7 | 2 | 5 | 2 | 0.870 | 0.288 |
| planboard-05 | identifier | 3 | 4 | 3 | 4 | 0.737 | 0.364 |
| planboard-06 | concept | 6 | 1 | 2 | 1 | 0.980 | 0.240 |
| switchyard-01 | concept | 4 | 1 | 1 | 3 | 0.733 | 0.359 |
| switchyard-02 | concept | 6 | 2 | 2 | 5 | 0.856 | 0.456 |
| switchyard-03 | concept | 6 | 1 | 2 | 6 | 0.684 | 0.295 |
| switchyard-04 | identifier | - | - | - | - | 0.827 | 0.342 |
| switchyard-05 | concept | - | 1 | 7 | 9 | 0.292 | 0.368 |
| switchyard-06 | concept | 2 | 1 | 1 | 1 | 0.968 | 0.315 |
| switchyard-07 | identifier | - | - | - | - | 0.953 | 0.280 |
| unanswerable-01 | unanswerable | - | - | - | - | 0.086 | 0.326 |
| unanswerable-02 | unanswerable | - | - | - | - | 0.204 | 0.231 |
| unanswerable-03 | unanswerable | - | - | - | - | 0.025 | 0.285 |
| unanswerable-04 | unanswerable | - | - | - | - | 0.198 | 0.385 |
| unanswerable-05 | unanswerable | - | - | - | - | 0.477 | 0.367 |
