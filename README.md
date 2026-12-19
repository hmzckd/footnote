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
| Quality | pytest, ruff, mypy (strict) |

## Run locally

1. Install [uv](https://docs.astral.sh/uv/) and Docker.
2. Start PostgreSQL:

   ```bash
   docker compose up -d
   ```

3. Copy `.env.example` to `.env`, set `FOOTNOTE_ADMIN_KEY` to a long random string and `FOOTNOTE_SWITCHYARD_KEY`
   to a Switchyard key that may use the `embed` alias (Switchyard runs on port 8700).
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

Settings come from `FOOTNOTE_*` environment variables or a `.env` file; see `.env.example`.

## Processing documents

An upload only stores the file and queues it. `footnote worker` takes queued documents one at a time with
`FOR UPDATE SKIP LOCKED`, so any number of workers can run side by side without taking the same document. It reads
the file, chunks it, sends the chunks to Switchyard's `embed` alias in batches of 32 (1,024-dimension vectors), and
writes the chunks and the document's `ready` status in one transaction. A document that cannot be read, or whose
embeddings fail, becomes `failed` with the reason in `error`.

Each chunk is stored with its embedding (pgvector HNSW index, cosine distance) and a generated `tsvector` for
full-text search (GIN index). The heading path is embedded together with the chunk's text.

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
| `GET /health` | none | Liveness |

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
