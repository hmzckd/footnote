# 1. Build retrieval as its own service behind the gateway

Date: 2026-12-19

## Status

Accepted

## Context

A model answers from what it saw in training. It has never seen a team's own documents, and when it does not know
something it often writes a confident, wrong answer. Pasting every document into every prompt does not fit in the
model's context and would pay for thousands of tokens on each question.

Retrieval-augmented generation solves this in two halves:

- **Ingestion**, once per document: read the text, split it into chunks, embed each chunk, store it.
- **Answering**, once per question: embed the question, find the closest chunks, give only those to the model and
  ask it to cite them.

Switchyard already gives teams one OpenAI-compatible endpoint with per-key budgets, fallback, caching and cost
tracking. The questions were where retrieval should live and how it should reach the models.

## Decision

1. Footnote is a **separate service and repository**, not a feature inside Switchyard. The gateway stays a thin,
   fast proxy that knows nothing about documents; Footnote owns documents, chunks, search and answers, and can be
   scaled and released on its own.
2. Footnote **never calls a model server directly**. Embeddings, reranking and answers go to Switchyard with the
   official `openai` client (`base_url` set to Switchyard) and a Switchyard virtual key of its own.
3. Footnote has **its own PostgreSQL database**. It does not read or write Switchyard's tables.
4. The service is written in Python 3.14 with FastAPI, async from the start, like Switchyard, so both services share
   one toolset.

## Consequences

- Budgets, fallback, response caching and per-request cost for Footnote's model calls come from the gateway; a
  question's cost shows up on Switchyard's dashboard under Footnote's key.
- Every model call has one more network hop. The gateway's added latency was measured in Switchyard's load test and
  is small next to the model's own time.
- If Switchyard is down, Footnote can neither ingest nor answer. It reports that as `503` and retries ingestion
  later instead of failing documents.
- Switchyard needs a rerank endpoint, which it does not have yet. It is added to Switchyard as its own step.
