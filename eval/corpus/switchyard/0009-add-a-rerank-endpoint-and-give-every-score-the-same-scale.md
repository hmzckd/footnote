# 9. Add a rerank endpoint and give every score the same scale

Date: 2026-12-20

## Status

Accepted

## Context

A retrieval service in front of the gateway finds a few dozen candidate passages for a question and needs a
reranker to put the best ones first: a cross-encoder such as `bge-reranker-v2-m3` that reads the question and each
passage together. All its model calls go through the gateway, so the gateway needs a rerank endpoint, with the same
keys, limits, usage records, metrics and fallback as chat and embeddings.

The OpenAI API has no rerank endpoint. Jina's `/v1/rerank`, Cohere's `/v2/rerank`, vLLM and llama.cpp's server share
one shape: `{model, query, documents, top_n, return_documents}` in, `{results: [{index, relevance_score,
document}], usage}` out. They do not share a scale. vLLM applies the model's sigmoid and returns 0 to 1; llama.cpp's
server returns the raw logit, any real number and often negative.

## Decision

1. **`POST /v1/rerank` in the shared shape**, with a new alias kind `rerank` (a chat or embedding alias answers
   `400` there, a rerank alias answers `400` on the other endpoints). Providers are called at `{base_url}/rerank`,
   so a llama.cpp server and a vLLM server both work as targets.
2. **Scores are always between 0 and 1.** A target declares `relevance: logit` in `config/models.yaml` and the
   gateway applies the sigmoid to its scores; `probability` (the default) passes them through. A client's threshold
   then means the same whichever target answered, including after a fallback.
3. **The gateway checks and finishes the answer:** an index outside the documents sent, the same index twice or a
   missing score is a `502` (and the next target is tried); results are sorted best first, cut to `top_n`, and the
   documents are filled in when `return_documents` is set and the server left them out.
4. **Usage is input only:** prompt tokens as the server reports them (`total_tokens` when it reports only that),
   estimated from characters when it reports nothing. The token budget reserves the estimate of the query once per
   document plus the documents, because a cross-encoder reads the query with every document.
5. The `rerank` alias points to a llama.cpp server with `bge-reranker-v2-m3` on port 8703 (`SWITCHYARD_RERANK_URL`).
   The fake provider answers `/v1/rerank` with the share of the query's words in each document, as probabilities or
   (`FAKE_RERANK_SCORES=logit`) as logits.

## Consequences

- Rerank requests appear in `/admin/usage`, the request, duration and token metrics and the Grafana dashboard under
  their alias, like any other request. They are not cached.
- The sigmoid assumes the logit belongs to a model trained with a sigmoid output, which holds for
  `bge-reranker-v2-m3` and other cross-encoders with one output. A model with another output (for example a
  generative reranker that compares the "yes" and "no" tokens) needs its server to return probabilities.
- Scores from different reranker models are still not comparable with each other: 0.4 from one model is not 0.4
  from another. A threshold has to be measured per model.
