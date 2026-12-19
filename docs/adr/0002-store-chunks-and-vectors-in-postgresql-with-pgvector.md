# 2. Store chunks and vectors in PostgreSQL with pgvector

Date: 2026-12-19

## Status

Accepted

## Context

Footnote has to store documents, chunks and one embedding per chunk, and search chunks in two ways: by vector
distance and by words. Every search must also be limited to one collection.

The options were a dedicated vector database (Qdrant, Weaviate, Milvus) next to PostgreSQL, or PostgreSQL alone
with the pgvector extension and its built-in full-text search.

## Decision

Use **PostgreSQL 18 with pgvector** for everything:

- documents, chunks and their embeddings live in the same database, so a chunk and its vector are written in one
  transaction and deleted together with their document;
- vector search uses a pgvector HNSW index with cosine distance;
- word search uses PostgreSQL's own full-text search (`tsvector` with a GIN index);
- both searches and their merge run as one SQL query, filtered by collection with a normal `WHERE` clause.

## Consequences

- One database to run, back up and test. Tests use the same `pgvector/pgvector:pg18` image as compose.
- There is no second store that can fall out of step with PostgreSQL after a failed write.
- HNSW is approximate and applies the collection filter after the index scan, so a small collection can get fewer
  results than asked for. pgvector's iterative index scans handle this; a test shows the problem first.
- A dedicated vector database scales further for hundreds of millions of vectors. Footnote's collections are far
  smaller, and moving the vectors out later would change the search module, not the API.
