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

3. Install the dependencies and start the API:

   ```bash
   uv sync
   uv run footnote api
   ```

4. Check it:

   ```bash
   curl http://127.0.0.1:8710/health
   ```

Settings come from `FOOTNOTE_*` environment variables or a `.env` file; see `.env.example`.

## Checks

```bash
uv run ruff check
uv run ruff format --check
uv run mypy
uv run pytest
```

## Documentation

- [GLOSSARY.md](GLOSSARY.md): the words this project uses
- [docs/adr](docs/adr): architecture decisions
