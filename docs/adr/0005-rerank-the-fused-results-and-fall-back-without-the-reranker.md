# 5. Rerank the fused results, and fall back without the reranker

Date: 2026-12-20

## Status

Accepted

## Context

The embedding model is a bi-encoder: it turns the question and each chunk into a vector separately, and the search
compares the vectors. That is fast, because the chunk vectors are computed once at upload, but one vector per text
is a rough summary of it. RRF then orders the chunks by how high both searches ranked them, not by whether a chunk
answers the question. On the Switchyard and Footnote docs, the chunks that explain `upstream_error` came 7th to 19th
of 40 after fusion.

A cross-encoder reads the question and one chunk together and returns one relevance score. It is far more precise,
and far too slow to run on every chunk of a collection, but fast enough for a few dozen.

Footnote also needs to know when it has nothing to answer with. The fused score cannot tell: the first chunk of a
list of useless chunks still scores `1/61`. A reranker's score can, because Switchyard puts every reranker on the
same 0 to 1 scale (Switchyard ADR 0009).

## Decision

1. **The first 30 fused results are reranked** through Switchyard's `rerank` alias (`bge-reranker-v2-m3` on a
   llama.cpp server) with `POST /v1/rerank`. The reranker gets the question as asked (no instruction) and each
   chunk as it was embedded: heading path, blank line, text. Results are sorted by the rerank score; equal scores
   keep the fused order. `top_k` cuts after reranking; a `top_k` above 30 makes the pool that large.
2. **A question is answerable when the best rerank score is at least 0.2.** Below that, `/query` (next step) will
   not call the chat model and will say that the documents do not contain the answer. 0.2 is a starting value,
   measured in the evaluation step.
3. **A broken reranker never breaks the search.** A Switchyard error, no answer within 10 seconds, an answer that
   does not score every document exactly once, or a score outside 0 to 1 is logged as a warning, and the search
   returns the fused order with `reranked: false`. Without rerank scores the answerable check falls back to the
   closest vector distance: at most 0.55. A missing embedding still fails the request (`502`), because without the
   question's vector there is no search at all.
4. **The client is a plain `httpx2` POST**, since the OpenAI client has no rerank call. The whole request runs
   under one `asyncio.timeout`: `httpx2`'s timeouts apply to each read and write, so a server that sends a byte
   every few seconds could hold a request much longer.
5. **`FOOTNOTE_RERANK_MODEL=` (empty) turns reranking off**, so that the evaluation can measure what it adds.

## Consequences

- The order of the final five depends on a model that reads every candidate with the question, which is what a
  user means by "relevant". The fused list only has to get the right chunk into the first 30.
- Reranking adds one model call to every search. On a GPU, 30 chunks take tens of milliseconds; on a CPU they can
  take seconds. The evaluation step measures it.
- A 403 because the Footnote key lacks the `rerank` alias also falls back silently, apart from the warning and
  `reranked: false` in every response. Search keeps working, at the cost of a configuration mistake that is easy
  to miss; the metrics step counts reranking failures.
- There is no circuit breaker: while the reranker is down, every search waits for Switchyard to fail. When the
  server refuses connections that takes milliseconds; when it hangs, up to the 10-second timeout.
- The two thresholds measure different things. While the reranker is down, some questions that were answerable
  are not, and the other way round.
- Tests and CI use a fake reranker that scores the share of the question's words found in a chunk. It checks the
  pipeline, not the quality; quality is measured with the real models on Colab.
- Alternatives: late-interaction models such as ColBERT (one more index of token vectors), an LLM as the reranker
  (slower and more expensive per chunk), or no reranker (identifier chunks stay at ranks 7 to 19).
