# 3. Use the documents table as the work queue

Date: 2026-12-19

## Status

Accepted

## Context

An upload answers `202` at once; reading, chunking and embedding a document happens later and can take minutes
for a long PDF. Something has to hold the waiting documents, hand each one to exactly one worker, survive a worker
that crashes half way, and let more workers share the load.

The options were a message broker (RabbitMQ, Kafka, Redis streams), a separate jobs table, or the `documents`
table itself.

## Decision

1. **The `documents` table is the queue.** A document with `status = 'queued'` and `next_attempt_at <= now()` is
   waiting. There is no second place that can disagree with the document's own status. A partial index
   (`WHERE status = 'queued'`) keeps the lookup small however many documents are ready.
2. **Claiming is one statement:** `UPDATE ... WHERE id = (SELECT id ... ORDER BY next_attempt_at, id LIMIT 1 FOR
   UPDATE SKIP LOCKED) RETURNING ...`. The row lock stops a second worker from taking the same document, and
   `SKIP LOCKED` makes it take the next one instead of waiting. The claim sets `status = 'processing'`, adds one to
   `attempts` and writes a lease: `locked_until = now() + 10 minutes`. The transaction commits at once, so no lock
   is held while the document is processed.
3. **The slow work happens outside any transaction:** reading the file (in a thread), chunking, and embedding in
   batches of 32 through Switchyard.
4. **The result is written only by the lease holder.** Finishing updates the document `WHERE status = 'processing'
   AND locked_until = <the lease from the claim>`, and only if that row is found are the old chunks deleted and the
   new ones inserted, in the same transaction. A worker whose lease was taken over, or whose document was deleted
   in the meantime, writes nothing.
5. Workers are a separate process (`footnote worker`) built from the same code as the API.

## Consequences

- No broker to run. PostgreSQL is already there, and a document and its chunks change in one transaction.
- A test with two workers and twelve documents showed the problem first: with a plain `SELECT` then `UPDATE`, both
  workers took the same documents (fourteen runs for twelve documents). With `FOR UPDATE SKIP LOCKED` every
  document is processed once.
- Each idle worker asks PostgreSQL once a second. That is fine for a handful of workers; hundreds would call for
  `LISTEN/NOTIFY` or a broker.
- A crashed worker leaves its document in `processing` until the lease runs out. Before it looks for work, every
  worker puts documents with an expired lease back in the queue, or marks them `failed` once they have used up
  their attempts, so a file that crashes the worker every time cannot loop forever.
