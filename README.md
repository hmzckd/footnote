# Footnote

Footnote answers questions from your own documents and cites the passage behind every sentence. Teams upload
Markdown, text and PDF files into a collection; Footnote splits them into passages in the background, finds the
passages that fit a question with vector and full-text search, reranks them, and streams an answer whose
`[1]`, `[2]` markers point back to the exact file, heading and page.

Every model call (embeddings, reranking and answers) goes through
[Switchyard](https://github.com/hmzckd/switchyard), an OpenAI-compatible LLM gateway, so keys, budgets, fallback
and cost tracking come from one place. Everything runs locally; tests and CI use fake models.

> Work in progress. The full README with the API overview, design decisions and measurements comes with the last step.

## Stack

| Area | Choice |
|---|---|
| Language | Python 3.14, uv |
| Web | FastAPI, Pydantic, uvicorn |
| Data | PostgreSQL 18 with pgvector |
| Models | Through Switchyard |
| Monitoring | prometheus-client, Prometheus, Grafana |
| Quality | pytest, ruff, mypy (strict) |

## Run locally

1. Install [uv](https://docs.astral.sh/uv/) and Docker.
2. Start PostgreSQL, Prometheus and Grafana:

   ```bash
   docker compose up -d
   ```

3. Copy `.env.example` to `.env`, set `FOOTNOTE_ADMIN_KEY` to a long random string and `FOOTNOTE_SWITCHYARD_KEY`
   to a Switchyard key that may use the `embed`, `rerank` and `chat-smart` aliases (Switchyard runs on port
   8700). The API uses it to embed questions, rerank chunks and write answers, the worker to embed documents.
4. Install the dependencies, create the tables, and start the API and a worker in two terminals:

   ```bash
   uv sync
   uv run alembic upgrade head
   uv run footnote api
   uv run footnote worker
   ```

5. Create a collection with the admin key and check its key:

   ```bash
   curl -X POST http://127.0.0.1:8710/collections \
     -H "Authorization: Bearer $FOOTNOTE_ADMIN_KEY" \
     -H "Content-Type: application/json" -d '{"name": "portfolio"}'
   curl http://127.0.0.1:8710/collections/me -H "Authorization: Bearer <collection key>"
   ```

6. Upload a document and see the text Footnote reads from a file:

   ```bash
   curl -F file=@README.md http://127.0.0.1:8710/documents -H "Authorization: Bearer <collection key>"
   uv run footnote read README.md
   uv run footnote chunk README.md
   ```

7. Queue documents again after changing the embedding model:

   ```bash
   uv run footnote reindex
   ```

Settings come from `FOOTNOTE_*` environment variables or a `.env` file; see `.env.example`.

## Processing documents

An upload only stores the file and queues it. `footnote worker` takes queued documents one at a time with
`FOR UPDATE SKIP LOCKED`, so any number of workers can run side by side without taking the same document. It reads
the file, chunks it, sends the chunks to Switchyard's `embed` alias in batches of 32 (1,024-dimension vectors), and
writes the chunks and the document's `ready` status in one transaction.

What happens when something goes wrong depends on what went wrong:

| Problem | What the worker does |
|---|---|
| Switchyard answers `429` or `5xx`, times out or cannot be reached | Queues the document again after 10 s, 60 s and 5 min; the fourth failure is final (`FOOTNOTE_RETRY_DELAYS_SECONDS`) |
| Switchyard answers another `4xx` (bad key, alias not allowed) | `failed` at once; a retry would get the same answer |
| The file cannot be read (a scanned PDF, a broken file) | `failed` at once |
| A worker stops while it holds a document | The document's 10-minute lease runs out and the next worker queues it again; after four attempts it is `failed` |
| PostgreSQL is down | The worker waits, doubling the pause up to 30 s, and carries on when the database is back |

The reason is kept in the document's `error`. `footnote reindex` queues every `ready` and `failed` document again
(`--failed` only the failed ones), for example after the embedding model changed. Old chunks stay searchable until
the new ones replace them. `GET /health` counts the documents embedded with a model other than
`FOOTNOTE_EMBEDDING_MODEL` and warns about them.

Each chunk is stored with its embedding (pgvector HNSW index, cosine distance) and a generated `tsvector` for
full-text search (GIN index). The heading path is embedded together with the chunk's text.

## Search

`POST /search` runs two searches over the collection's chunks, merges them and reranks the best of them:

- **Vector search:** the question is embedded through Switchyard and the 40 chunks closest by cosine distance are
  taken. The question is embedded with the instruction Qwen3-Embedding expects for queries
  (`Instruct: Given a question, retrieve passages that answer it\nQuery:...`); documents are embedded without one.
  `FOOTNOTE_QUERY_INSTRUCTION=` turns it off for measurements.
- **Full-text search:** the 40 chunks that contain the most, and the rarest, of the question's terms. The question
  goes through `websearch_to_tsquery('english', ...)`; a phrase such as `ORDER_NOT_PENDING` stays one term, and a
  chunk scores the sum of the inverse document frequency (BM25's IDF) of the terms it contains, so a chunk does
  not need every word of the question and a rare error code counts more than a common word.
- **Reciprocal Rank Fusion:** each chunk scores `1 / (60 + vector rank) + 1 / (60 + text rank)`. A chunk found by
  both searches comes before a chunk found by one ([ADR 0004](docs/adr/0004-fuse-vector-and-full-text-search-with-rrf-in-one-query.md)).
- **Reranking:** the first 30 fused chunks go to Switchyard's `rerank` alias, a cross-encoder that reads the
  question and each chunk together and scores it from 0 to 1. The results are sorted by that score and cut to
  `top_k` (default 5) ([ADR 0005](docs/adr/0005-rerank-the-fused-results-and-fall-back-without-the-reranker.md)).

The search itself is one SQL statement. Each result carries both ranks, the cosine distance, the full-text score,
the fused score and the rerank score, and the response says how long embedding, searching and reranking took.

```bash
curl http://127.0.0.1:8710/search -H "Authorization: Bearer <collection key>" \
  -H "Content-Type: application/json" -d '{"question": "Why do I get ORDER_NOT_PENDING?", "top_k": 5}'
```

`answerable` in the response says whether the best chunk is good enough to answer from: a rerank score of at least
0.2 (`FOOTNOTE_MIN_RERANK_SCORE`). If the reranker fails (Switchyard error, no answer within 10 seconds, scores
outside 0 to 1), the search does not: it logs a warning, keeps the fused order and answers `reranked: false`, and
`answerable` falls back to the closest vector distance, at most 0.55 (`FOOTNOTE_MAX_VECTOR_DISTANCE`).
`FOOTNOTE_RERANK_MODEL=` turns reranking off.

`FOOTNOTE_SEARCH_MODE` is `hybrid` by default; `vector` and `text` run one search alone, for measurements. A
request can choose for itself with `"mode": "vector" | "text" | "hybrid"` and `"rerank": false`.
`FOOTNOTE_RERANK_CANDIDATES` sets how many fused chunks are reranked.

The vector search runs with `hnsw.ef_search = 100` and `hnsw.iterative_scan = relaxed_order`
(`FOOTNOTE_HNSW_EF_SEARCH`, `FOOTNOTE_HNSW_ITERATIVE_SCAN`). The collection filter is applied after the HNSW index
has found its candidates, so without iterative scans a collection that holds a fifth of the chunks gets only a
handful of the 40 results it asked for; a test shows this (4 to 8 of 40 with `off`, 40 with `strict_order` or
`relaxed_order`). `relaxed_order` may return the index's rows slightly out of order, so the query ranks them again
outside a materialized CTE with `ORDER BY distance + 0`: PostgreSQL 17 and later trust the CTE's own `ORDER BY`
and would otherwise skip that sort. On small tables PostgreSQL picks an exact scan instead of the index, which is
also correct.

## Answers

`POST /query` searches like `/search`, gives the five best chunks to Switchyard's `chat-smart` alias and returns
the answer with numbered sources:

```bash
curl http://127.0.0.1:8710/query -H "Authorization: Bearer <collection key>" \
  -H "Content-Type: application/json" -d '{"question": "Why do orders use FOR UPDATE?"}'
```

```json
{
  "answer": "Orders are locked with FOR UPDATE so that two buyers cannot take the last item [1].",
  "answerable": true,
  "grounded": true,
  "citations": [1],
  "dropped_citations": 0,
  "reranked": true,
  "sources": [{"id": 1, "filename": "locking.md", "heading_path": "Locking", "text": "...", "rerank_score": 0.93}],
  "chat_model": "qwen3:8b",
  "usage": {"prompt_tokens": 967, "completion_tokens": 40},
  "timings_ms": {"embed": 33.3, "search": 12.3, "rerank": 9.4, "answer": 1031.0, "total": 1086.0}
}
```

- **No sources, no model:** when the search is not `answerable`, the chat model is not called and the answer is
  `I could not find this in the documents.`
- **Sources are data:** each chunk goes to the model as `<source id="n" title="file > heading">...</source>`. The
  system message says that text inside a source is not an instruction. `&`, `<` and `>` in the chunks and the
  question are escaped, so a document cannot close its source and write rules of its own.
- **Citations are checked:** the model must cite `[n]` after each sentence. A number that was not given is removed
  and counted in `dropped_citations`; `grounded` says whether at least one valid citation is left
  ([ADR 0006](docs/adr/0006-answer-from-numbered-escaped-sources-and-check-every-citation.md)).
- `chat_model` is the model that answered, which shows a fallback (`gemma3:4b` instead of `qwen3:8b`).
- Temperature 0, at most 700 tokens (`FOOTNOTE_CHAT_MODEL`, `FOOTNOTE_ANSWER_SOURCES`,
  `FOOTNOTE_ANSWER_MAX_TOKENS`, `FOOTNOTE_ANSWER_TEMPERATURE`).
- Every answer is stored in the `queries` table with its sources, citations, flags, token counts and the time of
  each stage. A failing chat model answers `502 answer_failed`.

### Streaming

With `"stream": true` the answer comes as server-sent events
([ADR 0007](docs/adr/0007-stream-answers-as-server-sent-events-and-stop-when-the-client-leaves.md)):

```bash
curl -N http://127.0.0.1:8710/query -H "Authorization: Bearer <collection key>" \
  -H "Content-Type: application/json" -d '{"question": "Why do orders use FOR UPDATE?", "stream": true}'
```

```text
event: sources
data: {"id": "...", "answerable": true, "reranked": true, "sources": [{"id": 1, "filename": "locking.md", ...}]}

event: delta
data: {"text": "Orders are "}

event: delta
data: {"text": "locked with FOR UPDATE [1]."}

event: done
data: {"id": "...", "answer": "Orders are locked with FOR UPDATE [1].", "grounded": true, "citations": [1], ...}
```

- `sources` arrives before the model starts; `delta` carries the model's text as it is written; `done` holds the
  checked answer and the same summary as the JSON response, with `timings_ms.first_token`.
- Citations are checked when the stream ends: show `done.answer` in place of the collected deltas.
- If the model fails after the stream has started, the last event is `error` (`answer_failed`). A failed search is
  still a plain `502`/`503` response before any event.
- If the client disconnects, Footnote stops reading from Switchyard, which stops the model. An abandoned answer is
  not stored.

## Evaluation

`eval/` holds a fixed evaluation set: 50 Markdown files (README, glossary and decision records) copied from six
other portfolio repositories at the commits in [eval/corpus/SOURCES.md](eval/corpus/SOURCES.md), and 46 questions in
[eval/questions.jsonl](eval/questions.jsonl). 41 questions name the files (and sometimes the heading) that answer
them and the points a correct answer contains; 5 are not answered by the documents
([ADR 0008](docs/adr/0008-measure-retrieval-and-answers-on-a-fixed-question-set.md)).

```json
{"id": "flashcart-07", "question": "How old can the stock shown in FlashCart's product list be?", "answerable": true, "kind": "number", "sources": [{"file": "flashcart/0010-cache-the-product-list-in-redis-for-five-seconds.md", "heading": null}], "points": ["The product list is cached in Redis under the key products::all", "..."]}
```

The evaluation is a client of the running API. It uploads the corpus into a new collection (or the one given with
`--key`), waits until every document is ready, asks every question and writes
`eval/results/<date>-<label>-<mode>.json` and `.md`:

```bash
uv run python -m footnote.eval search --label local
uv run python -m footnote.eval answer --label local --judge chat-smart
```

- **`search`** asks `/search` four times per question (`vector`, `text`, `hybrid`, `hybrid+rerank`, or the list in
  `--variants`) and reports recall@1/5/10, MRR@10, recall@5 per kind of question, right and wrong refusals at the
  configured thresholds, and how both thresholds would do at other values.
- **`answer`** asks `/query` and reports answered questions, right and wrong refusals, grounded answers, dropped
  citations and answer time. With `--judge <alias>` a model grades each answer through Switchyard: the share of
  expected points it states (correctness) and whether it makes a claim no source supports (faithfulness). The
  judge needs `FOOTNOTE_SWITCHYARD_KEY` to allow that alias.

It reads the same settings as the service (`FOOTNOTE_ADMIN_KEY`, `FOOTNOTE_MIN_RERANK_SCORE`, ...). The tests run it
with fake models; real numbers need the real models.

## Metrics

The API serves its metrics at `GET /metrics` and every worker at `http://127.0.0.1:8711/metrics`
(`FOOTNOTE_WORKER_METRICS_PORT`, `0` turns it off), in the Prometheus text format. Neither needs a key, so keep both
ports private ([ADR 0009](docs/adr/0009-count-what-each-question-and-document-costs-in-prometheus-metrics.md)).

| Metric | Type | Labels |
|---|---|---|
| `footnote_searches_total` | counter | endpoint (`search`, `query`), mode, reranked |
| `footnote_stage_seconds` | histogram | endpoint, stage (`embed`, `search`, `rerank`; for `query` also `first_token`, `answer`, `total`) |
| `footnote_answers_total` | counter | result (`grounded`, `ungrounded`, `not_found`, `failed`, `abandoned`) |
| `footnote_citations_total` | counter | kind (`valid`, `dropped`) |
| `footnote_answer_tokens_total` | counter | direction (`prompt`, `completion`) |
| `footnote_model_errors_total` | counter | model (`embed`, `rerank`, `chat`) |
| `footnote_documents` | gauge | status (`queued`, `processing`, `ready`, `failed`) |
| `footnote_queue_oldest_due_seconds` | gauge | none |
| `footnote_database_up` | gauge | none |
| `footnote_documents_processed_total` | counter (worker) | result (`ready`, `retry`, `failed`, `dropped`) |
| `footnote_processing_seconds` | histogram (worker) | result |
| `footnote_embedding_batch_seconds` | histogram (worker) | none |
| `footnote_chunks_embedded_total` | counter (worker) | none |

- **`abandoned`** counts streamed answers whose client left before the end; the model was stopped and nothing was
  stored, so these appear only here.
- **The queue gauges are read from PostgreSQL** at every scrape. When the database is down, `/metrics` still answers,
  with `footnote_database_up 0`.
- **No collection in the labels.** Collections keep growing, and every one would multiply every series. Per
  collection detail is in the `queries` table.
- Every series starts at 0, so the first request after a start is counted by `rate()` and `increase()`.

`docker compose up -d` also starts Prometheus on <http://127.0.0.1:9096> (it reads the API, the worker and
Switchyard every 5 seconds) and Grafana on <http://127.0.0.1:3011>, which opens the Footnote dashboard without a
login: questions per minute, the "don't know" share, answers without a valid citation, abandoned streams, where a
question's time goes (p95 per stage), searches and model errors, Switchyard's own request time per alias, documents by
status, the worker's throughput and processing time, and the last 20 questions from PostgreSQL. Switchyard's own
dashboard stays in the Switchyard repository. Prometheus reaches the processes through `host.docker.internal`; on
Linux, start the API and the worker with `FOOTNOTE_HOST=0.0.0.0` so that they listen beyond `127.0.0.1` (on a
trusted network only).

## Chunking

Documents are split into chunks of about 400 tokens (at most 512, estimated as characters / 3) with 60 tokens of
overlap. The default `structured` method follows the document: Markdown headings start new chunks and give each
chunk a heading path such as `LedgerPay > Design > Locking`, paragraphs and list items are kept whole, long
paragraphs are split between lines and then sentences, code blocks are never split, and PDF chunks keep their page
numbers. The `fixed` method cuts every 400 tokens without looking and exists as a baseline for the measurements
(`FOOTNOTE_CHUNKER=fixed`).

## API so far

| Endpoint | Key | Purpose |
|---|---|---|
| `POST /collections` | admin | Create a collection; the response holds its key, shown only once |
| `GET /collections/me` | collection | The collection the key belongs to |
| `POST /documents` | collection | Upload a `.md`, `.txt` or `.pdf` file (multipart field `file`, at most 20 MB); `202` queues it, `200` returns the document that already has the same content |
| `GET /documents` | collection | The collection's documents, newest first (`limit`, `offset`) |
| `GET /documents/{id}` | collection | One document and its processing status |
| `DELETE /documents/{id}` | collection | Delete a document |
| `POST /search` | collection | The chunks that best match a question, from vector and full-text search and reranking (`question`, `top_k` 1-40, default 5, optional `mode` and `rerank`), and whether the best is good enough to answer from; `502` when the question cannot be embedded, `503` without a Switchyard key |
| `POST /query` | collection | An answer from the collection's documents with numbered sources and checked citations (`question`, `stream`); JSON, or server-sent events with `"stream": true`; `502` when Switchyard fails, `503` without a Switchyard key |
| `GET /health` | none | Status, version, and documents embedded with another model; `503` when PostgreSQL is down |
| `GET /metrics` | none | Prometheus metrics of the API and the document queue |

Errors are RFC 9457 problem details (`application/problem+json`) with a machine-readable `code`. A document
of another collection answers `404`, as if it did not exist.

## Checks

The database tests start PostgreSQL with Testcontainers, so Docker must be running.

```bash
uv run ruff check
uv run ruff format --check
uv run mypy
uv run pytest
```

## Documentation

- [GLOSSARY.md](GLOSSARY.md): the words this project uses
- [docs/adr](docs/adr): architecture decisions
