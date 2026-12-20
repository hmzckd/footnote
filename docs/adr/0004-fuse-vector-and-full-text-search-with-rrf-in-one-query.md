# 4. Fuse vector and full-text search with RRF in one query

Date: 2026-12-20

## Status

Accepted

## Context

Vector search finds passages that mean the same as the question, even in other words, but it blurs rare exact
terms: an error code such as `ORDER_NOT_PENDING`, a class name or a version number is one small part of a vector
that is mostly about the words around it. Full-text search finds exactly those terms, but misses a passage that
says the same thing in different words. A test question about `ORDER_NOT_PENDING` put the chunk that defines the
code last of four with vector search alone.

The two searches score on different scales: cosine distance (0 to 2, smaller is better) and a full-text score (0 to
unbounded, larger is better). Adding the scores would need weights that change with every corpus.

## Decision

1. **Both searches run, each takes 40 candidates.** Vector search as before (HNSW with
   `iterative_scan = relaxed_order`), full-text search on the generated `tsv` column (GIN index).
2. **Any word of the question may match, and rare words count more.** `websearch_to_tsquery('english', question)`
   turns `Why do I get ORDER_NOT_PENDING?` into `'get' & 'order' <2> 'pend'`: as it is, every word would have to
   appear, and a natural question almost never has all its words in one chunk. Footnote splits it into its terms
   (`'get'`, `'order' <2> 'pend'`; a phrase such as an identifier or words in quotes stays one term, a negated word
   is dropped) and scores a chunk by the sum of the inverse document frequency of the terms it contains,
   `ln(1 + (N - n + 0.5) / (n + 0.5))` with `N` chunks in the collection and `n` of them containing the term (the
   IDF of BM25). The first version joined the terms with OR and ranked with `ts_rank_cd`; against the real
   Switchyard README a question about `upstream_error` ranked chunks that said "get" three times above the chunk
   that explains `upstream_error`, because `ts_rank_cd` does not know which words are rare.
3. **Reciprocal Rank Fusion merges the lists by rank only:** `score = 1 / (60 + vector rank) + 1 / (60 + text
   rank)`, a missing rank adding nothing. A chunk both searches found beats one only a single search found, and
   neither scale has to be tuned. `k = 60` is the value of the original paper (Cormack, Clarke and Büttcher, 2009).
4. **One SQL statement with CTEs** does both searches, the fusion and the join to the chunk text, in the same
   transaction as the HNSW settings: one round trip, one snapshot of the data.
5. `FOOTNOTE_SEARCH_MODE=vector|text|hybrid` and the candidate counts and `k` are settings, so that the evaluation
   can measure each part. `/search` returns both ranks, both scores and the fused score of every chunk.

## Consequences

- Questions with identifiers, error codes and names find their chunk even when the vectors rank it low.
- With `k = 60` the fused scores are close together (`1/61` against `1/62`), so a chunk found by both searches
  beats every chunk found by only one, even at rank 40 in both (`2/100` against `1/61`). This is what RRF is meant
  to do, but a strong result of one search can be pushed down by weak results of both; reranking decides the final
  order.
- Full-text search uses the `english` configuration only. Stop words (`not`, `the`) are dropped, words are
  stemmed (`pending` → `pend`), and other languages are not stemmed.
- The full-text score is only the IDF part of BM25: a term counts once per chunk however often it appears, and
  chunk length is ignored. The document frequencies are counted at query time with the GIN index, which is cheap
  for a few terms and a few thousand chunks. A BM25 extension such as ParadeDB's `pg_search` would do all of it,
  but it is not in the `pgvector/pgvector` image and would be one more moving part.
- Elasticsearch or OpenSearch would bring BM25 and analyzers, at the cost of a second system to run and keep in
  sync with PostgreSQL.
