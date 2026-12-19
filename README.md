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

3. Copy `.env.example` to `.env` and set `FOOTNOTE_ADMIN_KEY` to a long random string.
4. Install the dependencies, create the tables and start the API:

   ```bash
   uv sync
   uv run alembic upgrade head
   uv run footnote api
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
   ```

Settings come from `FOOTNOTE_*` environment variables or a `.env` file; see `.env.example`.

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
