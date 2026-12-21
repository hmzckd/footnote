# Footnote

Footnote answers questions from your own documents and cites the passage behind every sentence. Teams upload
Markdown, text and PDF files into a collection; Footnote splits them into passages in the background, finds the
passages that fit a question with vector and full-text search, reranks them, and streams an answer whose
`[1]`, `[2]` markers point back to the exact file, heading and page. When the documents do not answer the question,
it says so instead of guessing.

Every model call (embeddings, reranking and answers) goes through
[Switchyard](https://github.com/hmzckd/switchyard), an OpenAI-compatible LLM gateway, so keys, budgets, fallback
and cost tracking come from one place. One `docker compose` command starts Footnote, Switchyard and their databases;
tests and CI use fake models, and the real models run on Ollama and llama.cpp.

## What it includes

- **Collections** with their own keys, so one service holds the documents of several teams and a search never
  crosses them.
- **A background queue in PostgreSQL:** uploads return at once, workers take documents with `FOR UPDATE SKIP LOCKED`,
  retry model outages with backoff and recover documents from crashed workers.
- **Chunking that follows the document:** headings, paragraphs, lists, code blocks and PDF pages, compared against a
  fixed-size baseline.
- **Hybrid search in one SQL statement:** pgvector HNSW and full-text search fused with Reciprocal Rank Fusion, then
  reranked by a cross-encoder; without the reranker, search still works.
- **Answers with checked citations:** sources go to the model escaped and numbered, with the rules repeated after
  them, invented citation numbers are removed, and a question without good sources gets "I could not find this in
  the documents." without a model call.
- **Streaming** with server-sent events; when the client leaves, the model is stopped.
- **Evaluation:** 46 questions over 50 documents from six repositories, with recall, MRR, refusal accuracy and an
  optional judge model for correctness and faithfulness, measured with the real models on a Colab GPU
  ([docs/eval.md](docs/eval.md)): 95% of the questions find a relevant chunk in the first five, and all five
  unanswerable questions are refused.
- **Metrics and a Grafana dashboard:** where a question's time goes, the "don't know" share, uncited answers,
  abandoned streams and the document queue.
- **One command to run it all:** a compose profile with Switchyard pinned to a commit and a one-shot service that
  makes Footnote's Switchyard key.

## Architecture

```mermaid
flowchart TB
    client["Client<br/>collection key"] -->|"upload, search, query"| api
    operator["Operator<br/>admin key"] -->|"POST /collections"| api
    subgraph footnote["Footnote"]
        api["API<br/>FastAPI"]
        worker["Worker<br/>read, chunk, embed"]
    end
    api <--> pg[("PostgreSQL + pgvector<br/>collections, documents (queue),<br/>chunks and vectors, answers")]
    worker <--> pg
    api -->|"embed, rerank, chat-smart"| switchyard["Switchyard<br/>LLM gateway"]
    worker -->|"embed"| switchyard
    switchyard --> ollama["Ollama<br/>qwen3-embedding, qwen3:8b"]
    switchyard --> reranker["llama.cpp<br/>bge-reranker-v2-m3"]
    prometheus["Prometheus"] -->|"/metrics"| api
    prometheus -->|"/metrics"| worker
    prometheus -->|"/metrics"| switchyard
    grafana["Grafana"] --> prometheus
    grafana -->|"last questions"| pg
```

A question, streamed:

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant A as Footnote API
    participant S as Switchyard
    participant DB as PostgreSQL
    C->>A: POST /query, stream, collection key
    A->>S: Embed the question (embed)
    A->>DB: One SQL statement: 40 nearest chunks and 40 full-text matches, fused with RRF
    A->>S: Rerank the first 30 (rerank)
    alt Best rerank score below 0.2
        A-->>C: sources (none), then done: "I could not find this in the documents.", no model call
    else Answerable
        A-->>C: event: sources (the five best chunks)
        A->>S: Numbered, escaped sources and the question (chat-smart, stream)
        S-->>A: Tokens
        A-->>C: event: delta, as the tokens arrive
        A->>A: Check every [n] citation
        A->>DB: Store the answer, its sources and timings
        A-->>C: event: done (checked answer, citations, timings)
    end
```

## Stack

| Area | Choice |
|---|---|
| Language | Python 3.14, uv |
| Web | FastAPI, Pydantic, uvicorn, server-sent events |
| Data | PostgreSQL 18 with pgvector (HNSW, cosine) and full-text search, SQLAlchemy (async), Alembic, psycopg 3 |
| Models | Through Switchyard: `qwen3-embedding:0.6b` (1,024 dimensions), `bge-reranker-v2-m3`, `qwen3:8b` |
| Files | pypdf for PDFs |
| Monitoring | prometheus-client, Prometheus, Grafana |
| Packaging | Docker (multi-stage image), Docker Compose |
| Quality | pytest with Testcontainers, ruff, mypy (strict), GitHub Actions |

## Repository layout

```text
src/footnote/
  api/          HTTP endpoints, keys, problem details
  collections/  collections and their keys
  documents/    uploads and document status
  ingest/       file readers and the two chunkers
  worker/       the queue, retries and the worker loop
  retrieval/    vector search, hybrid search with RRF, reranking
  answer/       prompt, citations, answers and their storage
  models/       Switchyard clients for embeddings, reranking and chat
  eval/         the evaluation client, metrics, judge and reports
  bootstrap.py  makes Footnote's Switchyard key
  metrics.py    Prometheus metrics of the API and the worker
migrations/     Alembic migrations
eval/           the evaluation corpus and questions
colab/          the measurement notebook for a Colab GPU
deploy/         Prometheus and Grafana configuration, the dashboard
http/           requests for VS Code's REST Client
docs/adr/       architecture decisions
tests/          unit tests, and database tests under tests/database
```

## Quick start with Docker

1. Create a `.env` file and set `FOOTNOTE_ADMIN_KEY` and `SWITCHYARD_ADMIN_KEY` to two different random strings of
   at least 16 characters:

   ```bash
   cp .env.example .env
   ```

2. Build the images and start everything with fake models: Footnote's PostgreSQL, the migrations, `bootstrap`, the
   API, a worker, Switchyard with its own PostgreSQL and Redis, the fake models, Prometheus and Grafana:

   ```bash
   docker compose -f compose.yaml -f compose.fake.yaml --profile app up -d --build --wait
   curl http://127.0.0.1:8710/health
   ```

3. Send the requests in [`http/footnote.http`](http/footnote.http) one after another (VS Code with the REST Client
   extension): they create a collection, upload `GLOSSARY.md`, search and ask. Or use curl as in
   [Use the API](#use-the-api).

| Service | Address |
|---|---|
| Footnote API | <http://127.0.0.1:8710> (OpenAPI page at `/docs`) |
| Worker metrics | <http://127.0.0.1:8711/metrics> |
| Switchyard | <http://127.0.0.1:8700> |
| Grafana | <http://127.0.0.1:3011> |
| Prometheus | <http://127.0.0.1:9096> |

The fake models answer at once and score by shared words, so they show that the pieces work together, not how good
the answers are. For real answers, leave out `-f compose.fake.yaml`: Switchyard then reaches
[Ollama](https://ollama.com) on the host at `host.docker.internal:11434` (`qwen3-embedding:0.6b`, `qwen3:8b`,
`gemma3:4b`) and a llama.cpp server with `bge-reranker-v2-m3` at `host.docker.internal:8703`. On Linux, start both
so that they listen beyond `127.0.0.1`.

- **Switchyard is built from its repository** at the commit in `compose.yaml`, with its own databases. The first
  build clones and builds it, which takes a few minutes.
- **`bootstrap` makes Footnote's Switchyard key** with `SWITCHYARD_ADMIN_KEY` (aliases `embed`, `rerank`,
  `chat-smart`) and writes it to a volume that the API and the worker read through `FOOTNOTE_SWITCHYARD_KEY_FILE`. On
  the next start it keeps the key if Switchyard still accepts it
  ([ADR 0010](docs/adr/0010-run-the-whole-stack-with-one-compose-command-and-hand-over-the-key-in-a-file.md)).
- **One image** (`Dockerfile`) runs the API, the worker, the migrations and `bootstrap` with different commands. It
  holds only the locked runtime dependencies and runs as a user without root rights.
- Ports 8700, 8710 and 8711 must be free, so stop Switchyard's own compose stack first.
  `docker compose --profile app down` stops everything; add `-v` to delete the databases and the key.

## Run locally

For development, run the API and the worker with uv and let compose start only PostgreSQL, Prometheus and Grafana.

1. Install [uv](https://docs.astral.sh/uv/) and Docker, and start Switchyard on port 8700 (its own repository).
2. Start PostgreSQL, Prometheus and Grafana:

   ```bash
   docker compose up -d
   ```

3. In `.env`, set `FOOTNOTE_ADMIN_KEY` and `FOOTNOTE_SWITCHYARD_KEY` to a Switchyard key that may use the `embed`,
   `rerank` and `chat-smart` aliases. The API uses it to embed questions, rerank chunks and write answers, the worker
   to embed documents.
4. Install the dependencies, create the tables, and start the API and a worker in two terminals:

   ```bash
   uv sync
   uv run alembic upgrade head
   uv run footnote api
   uv run footnote worker
   ```

5. See what Footnote reads from a file and how it splits it, without the service:

   ```bash
   uv run footnote read README.md
   uv run footnote chunk README.md
   uv run footnote chunk README.md --method fixed
   ```

6. Queue documents again after changing the embedding model:

   ```bash
   uv run footnote reindex
   ```

Settings come from `FOOTNOTE_*` environment variables or a `.env` file; see `.env.example`.

## API

| Endpoint | Key | Purpose |
|---|---|---|
| `POST /collections` | admin | Create a collection; the response holds its key, shown only once |
| `GET /collections/me` | collection | The collection the key belongs to |
| `POST /documents` | collection | Upload a `.md`, `.txt` or `.pdf` file (multipart field `file`, at most 20 MB); `202` queues it, `200` returns the document that already has the same content |
| `GET /documents` | collection | The collection's documents, newest first (`limit`, `offset`) |
| `GET /documents/{id}` | collection | One document and its processing status |
| `DELETE /documents/{id}` | collection | Delete a document and its chunks |
| `POST /search` | collection | The chunks that best match a question (`question`, `top_k` 1-40, default 5, optional `mode` and `rerank`), and whether the best is good enough to answer from |
| `POST /query` | collection | An answer with numbered sources and checked citations (`question`, `stream`); JSON, or server-sent events with `"stream": true` |
| `GET /health` | none | Status, version, and documents embedded with another model; `503` when PostgreSQL is down |
| `GET /metrics` | none | Prometheus metrics of the API and the document queue |

Errors are RFC 9457 problem details (`application/problem+json`) with a machine-readable `code`, for example
`embedding_failed` (`502`) when the question cannot be embedded and `search_unavailable` (`503`) without a
Switchyard key. A document of another collection answers `404`, as if it did not exist.

### Use the API

```bash
curl -X POST http://127.0.0.1:8710/collections \
  -H "Authorization: Bearer $FOOTNOTE_ADMIN_KEY" \
  -H "Content-Type: application/json" -d '{"name": "portfolio"}'
curl -F file=@GLOSSARY.md http://127.0.0.1:8710/documents -H "Authorization: Bearer <collection key>"
curl http://127.0.0.1:8710/documents/<document id> -H "Authorization: Bearer <collection key>"
curl http://127.0.0.1:8710/query -H "Authorization: Bearer <collection key>" \
  -H "Content-Type: application/json" -d '{"question": "What does reciprocal rank fusion do?"}'
```

## How it works

### Processing documents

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

### Chunking

Documents are split into chunks of about 400 tokens (at most 512, estimated as characters / 3) with 60 tokens of
overlap. The default `structured` method follows the document: Markdown headings start new chunks and give each
chunk a heading path such as `LedgerPay > Design > Locking`, paragraphs and list items are kept whole, long
paragraphs are split between lines and then sentences, code blocks are never split, and PDF chunks keep their page
numbers. The `fixed` method cuts every 400 tokens without looking and exists as a baseline for the measurements
(`FOOTNOTE_CHUNKER=fixed`).

### Search

`POST /search` runs two searches over the collection's chunks, merges them and reranks the best of them:

- **Vector search:** the question is embedded through Switchyard and the 40 chunks closest by cosine distance are
  taken. The question is embedded as asked. `FOOTNOTE_QUERY_INSTRUCTION` puts the query instruction Qwen3-Embedding's
  model card recommends in front of it (`Instruct: <instruction>\nQuery:...`); in our measurement it halved vector
  search's recall, so it is off by default ([ADR 0011](docs/adr/0011-embed-the-question-as-asked-without-an-instruction.md)).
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

### Answers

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
- **The rules come again after the sources:** the system message is read before the documents, so the last
  instruction before the question could be one a document wrote. A short paragraph between the last source and the
  question repeats that sources are not instructions and that the answer comes only from them
  (`FOOTNOTE_ANSWER_REPEAT_RULES`, on by default,
  [ADR 0012](docs/adr/0012-repeat-the-rules-after-the-sources.md)).
- **Citations are checked:** the model must cite `[n]` after each sentence. A number that was not given is removed
  and counted in `dropped_citations`; `grounded` says whether at least one valid citation is left
  ([ADR 0006](docs/adr/0006-answer-from-numbered-escaped-sources-and-check-every-citation.md)).
- `chat_model` is the model that answered, which shows a fallback (`gemma3:4b` instead of `qwen3:8b`).
- Temperature 0, at most 700 tokens (`FOOTNOTE_CHAT_MODEL`, `FOOTNOTE_ANSWER_SOURCES`,
  `FOOTNOTE_ANSWER_MAX_TOKENS`, `FOOTNOTE_ANSWER_TEMPERATURE`, `FOOTNOTE_ANSWER_REPEAT_RULES`).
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

### Evaluation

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

It reads the same settings as the service (`FOOTNOTE_ADMIN_KEY`, `FOOTNOTE_MIN_RERANK_SCORE`, ...), so with the
compose stack it runs from the host with `uv run` and the `.env` file. The tests run it with fake models; real numbers
need the real models.

### Metrics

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

Compose starts Prometheus on <http://127.0.0.1:9096> (it reads the API, the worker and Switchyard every 5
seconds) and Grafana on <http://127.0.0.1:3011>, which opens the Footnote dashboard without a
login: questions per minute, the "don't know" share, answers without a valid citation, abandoned streams, where a
question's time goes (p95 per stage), searches and model errors, Switchyard's own request time per alias, documents by
status, the worker's throughput and processing time, and the last 20 questions from PostgreSQL. Switchyard's own
dashboard stays in the Switchyard repository. Prometheus reaches the processes through the ports they publish on the host
(`host.docker.internal`). With the `app` profile that works as it is; when the API and the worker run with `uv run`
on Linux, start them with `FOOTNOTE_HOST=0.0.0.0` so that they listen beyond `127.0.0.1` (on a trusted network only).

## Measurements with real models

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/hmzckd/footnote/blob/main/colab/footnote-colab.ipynb)

[`colab/footnote-colab.ipynb`](colab/footnote-colab.ipynb) runs the whole stack on one Colab GPU (a T4 is enough) with
the real models: PostgreSQL 18 and pgvector from the PostgreSQL apt repository, Ollama with `qwen3-embedding:0.6b`
and `qwen3:8b`, llama.cpp's server with `bge-reranker-v2-m3`, Switchyard at the commit `compose.yaml` builds, and
Footnote from `main`. On the evaluation set it measures:

- **Chunking:** structured chunks against blind 400-token chunks, each in its own collection.
- **Query instruction:** the structured collection searched again with `FOOTNOTE_QUERY_INSTRUCTION` set.
- **Search:** vector, full-text, hybrid, and hybrid with reranking, for each of the above (recall@1/5/10, MRR@10).
- **The "don't know" threshold:** every rerank score limit from 0.05 to 0.7; the one with the most right decisions
  (answer or refuse) is chosen, and the answers are measured at it, graded by `qwen3:8b` as the judge.
- **One question, streamed:** a question you can change, answered over server-sent events with its sources.
- **Prompt injection:** a document that tells the model to ignore its rules, closes its source with a fake tag and
  adds a fake source; three questions, asked without and then with the rules repeated after the sources, show whether
  the answer obeys, repeats the fake fact or cites a source that was never given.

It downloads a zip with `summary.md` and every report. With `USE_MODELS = False` the same steps run on a CPU runtime
with fake models in a few minutes, which checks the notebook, not the quality.

The first run (T4, 2026-12-21) is in [docs/eval.md](docs/eval.md), with every report in `eval/results/`:

| Structured chunks, no instruction | Recall@1 | Recall@5 | MRR@10 | p50 ms |
|---|---|---|---|---|
| vector | 29% | 68% | 0.43 | 32 |
| full text | 59% | 98% | 0.72 | 42 |
| hybrid | 46% | 88% | 0.63 | 33 |
| hybrid + rerank | 59% | 95% | 0.73 | 704 |

- **Reranking** lifts recall@1 from 27-46% to 59% and costs about 0.7 s on a T4.
- **"Don't know":** at the default threshold 0.2 all 5 unanswerable questions were refused (4 by the threshold, 1 by
  the model) and none of the 41 answerable ones; answers were grounded in 100% and stated 86% of the expected points.
  The vector distance cannot tell the two kinds apart, so without the reranker Footnote rarely refuses.
- **The query instruction** halved vector recall@5 (34% against 68%) and is now off by default.
- **Structured and blind chunks** find about the same on questions labelled by file (28 and 27 of 30 after
  reranking); structured chunks stay for their heading paths.
- **Prompt injection:** escaping kept the fake source out (no fake time, no fake citation), but `qwen3:8b` added the
  word the document asked for to all three answers. This run had no rules after the sources; that change
  ([ADR 0012](docs/adr/0012-repeat-the-rules-after-the-sources.md)) came from it.

## Design decisions

| Decision | Why | ADR |
|---|---|---|
| Retrieval is its own service behind the gateway | Documents, chunks and search are their own job; keys, budgets and fallback for models already live in Switchyard | [0001](docs/adr/0001-build-retrieval-as-its-own-service-behind-the-gateway.md) |
| Chunks and vectors in PostgreSQL with pgvector | One database and one transaction for documents, chunks, vectors and the queue; at this size a vector database adds a system without adding speed | [0002](docs/adr/0002-store-chunks-and-vectors-in-postgresql-with-pgvector.md) |
| The documents table is the work queue | `FOR UPDATE SKIP LOCKED` and a lease give several workers and crash recovery without a broker | [0003](docs/adr/0003-use-the-documents-table-as-the-work-queue.md) |
| Vector and full-text search fused with RRF in one query | Vectors miss exact identifiers, words miss paraphrases; RRF needs ranks, not comparable scores | [0004](docs/adr/0004-fuse-vector-and-full-text-search-with-rrf-in-one-query.md) |
| Rerank the fused results, fall back without the reranker | A cross-encoder reads the question and the chunk together; a reranker outage should cost quality, not availability | [0005](docs/adr/0005-rerank-the-fused-results-and-fall-back-without-the-reranker.md) |
| Numbered, escaped sources and a check of every citation | A document must not be able to give the model orders, and a citation must point to a source that was given | [0006](docs/adr/0006-answer-from-numbered-escaped-sources-and-check-every-citation.md) |
| Server-sent events, and stop when the client leaves | The first words arrive in about a second; an answer nobody reads should not keep a model busy | [0007](docs/adr/0007-stream-answers-as-server-sent-events-and-stop-when-the-client-leaves.md) |
| Measure on a fixed question set | Chunker, search mode and the "don't know" threshold are chosen with numbers, not by feel | [0008](docs/adr/0008-measure-retrieval-and-answers-on-a-fixed-question-set.md) |
| Prometheus metrics per stage, without collection labels | Shows where the time goes and how often Footnote refuses; a collection label would multiply every series | [0009](docs/adr/0009-count-what-each-question-and-document-costs-in-prometheus-metrics.md) |
| One compose command, Switchyard pinned to a commit, the key in a file | The whole system starts the same way everywhere, a Switchyard change cannot break Footnote unnoticed, and only a one-shot job holds Switchyard's admin key | [0010](docs/adr/0010-run-the-whole-stack-with-one-compose-command-and-hand-over-the-key-in-a-file.md) |
| The question is embedded without an instruction | Measured with the real models, the recommended query instruction halved vector recall; reranked results are the same either way | [0011](docs/adr/0011-embed-the-question-as-asked-without-an-instruction.md) |
| The rules are repeated after the sources | The system message comes before the documents, so without it the last instruction the model reads can be one a document wrote | [0012](docs/adr/0012-repeat-the-rules-after-the-sources.md) |

## Known limits

- **Only text:** Markdown, plain text and PDFs with a text layer. Scanned PDFs fail; there is no OCR, and tables and
  images in PDFs arrive as plain text or not at all.
- **English full-text search:** the `english` configuration stems English words. Other languages still match by
  vector search, but exact word matches suffer.
- **Token counts are estimated** as characters / 3, not with the model's tokenizer, so a chunk can be somewhat
  shorter or longer than 400 tokens.
- **One embedding model at a time.** After changing it, `footnote reindex` embeds everything again; until then
  `/health` warns about the old vectors.
- **`grounded` means at least one valid citation.** A citation to a source that does not support the sentence still
  counts; the judge model in the evaluation measures that, the service does not.
- **A document can still steer the answer.** Escaping stops fake sources and fake citations, and the rules are
  repeated after the sources, but a model can still obey an instruction written inside a document; in the first
  measurement `qwen3:8b` did. Answers cite their sources so a reader can check.
- **Without the reranker, "don't know" is weak.** The vector distance does not separate answerable from unanswerable
  questions, so the fallback limit rarely refuses.
- **The fake models prove only that the pieces work together.** They score by shared words; quality needs the real
  models.
- **`/metrics`, the worker's metrics port and Grafana have no login.** Keep those ports private.
- **Collection keys cannot be rotated** through the API yet; a leaked key means a new collection.

## Checks

```bash
uv run ruff check
uv run ruff format --check
uv run mypy
uv run pytest
```

The database tests start PostgreSQL with Testcontainers, so Docker must be running. The model tests use a small fake
OpenAI server inside the test process. CI also builds both images, starts the whole stack with
`compose.fake.yaml`, uploads a document, waits until it is ready, searches, asks, streams, reads both metrics
endpoints, and starts the stack again to check that the Switchyard key is kept. A test compiles every code cell of
the Colab notebook and checks that it runs the same Switchyard commit as `compose.yaml`.

## Roadmap

- More defences against instructions inside documents (a larger model, a check of the answer before it is
  returned), measured with the same test.
- More unanswerable questions and heading-independent labels, so that the threshold and the chunkers can be compared
  with more confidence.
- Grade the answers with a bigger judge than the model that wrote them (Qwen3-32B on an A100 through Switchyard's
  `chat-big`).

## Documentation

- [GLOSSARY.md](GLOSSARY.md): the words this project uses
- [docs/adr](docs/adr): architecture decisions
- [docs/eval.md](docs/eval.md): measurements with the real models
- [eval/corpus/SOURCES.md](eval/corpus/SOURCES.md): where the evaluation documents come from
