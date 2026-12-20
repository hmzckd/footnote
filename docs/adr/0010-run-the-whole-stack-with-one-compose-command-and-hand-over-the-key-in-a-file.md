# 10. Run the whole stack with one compose command and hand over the key in a file

Date: 2026-12-20

## Status

Accepted

## Context

Footnote needs five things to answer a question: its PostgreSQL, its API, at least one worker, Switchyard (with its
own PostgreSQL and Redis) and the models behind Switchyard. Until now each was started by hand, and the Switchyard
key was made with a `curl` call and pasted into `.env`. Switchyard lives in another repository and keeps changing; a
change there should not break Footnote without anyone noticing. CI has no models and no GPU, and the models of this
project run on Colab, not on the development machine.

## Decision

1. **One image for the API, the worker and the one-shot jobs**, built in two stages like Switchyard's: uv installs the
   locked dependencies into a virtual environment, and only that environment, `alembic.ini` and the migrations go
   into a `python:3.14-slim` image that runs as an unprivileged user (uid 10001). The command decides the role.
2. **A compose `app` profile.** `docker compose --profile app up --build --wait` starts Footnote's PostgreSQL,
   `migrate` (one shot), `bootstrap` (one shot), the API (8710) and a worker (8711), and Switchyard with its own
   PostgreSQL, Redis and migration. Without the profile, compose starts only what the tests and local development
   need (PostgreSQL, Prometheus, Grafana), as before.
3. **Switchyard is built from its repository at a fixed commit** (`https://github.com/hmzckd/switchyard.git#<sha>`,
   the SY-18 commit). Moving to a newer Switchyard is a one-line change that CI checks. Its databases are separate
   services, so the two projects never share tables.
4. **`bootstrap` makes Footnote's Switchyard key and writes it to a file.** `footnote switchyard-key` asks Switchyard
   with the saved key which aliases it may use; if the key still works and allows `embed`, `rerank` and
   `chat-smart`, it is kept, otherwise a new key is created through `POST /admin/keys` with `SWITCHYARD_ADMIN_KEY`
   and written (mode 600, replaced in one step) to a named volume. The API and the worker mount that volume read-only
   and read the key from `FOOTNOTE_SWITCHYARD_KEY_FILE`. They start only after `bootstrap` has succeeded.
5. **Models stay outside compose.** By default Switchyard reaches Ollama and the reranker on the host
   (`host.docker.internal:11434` and `:8703`). `compose.fake.yaml` adds Switchyard's fake provider in their place,
   pretending to be Ollama and llama.cpp, for CI and for machines without models.
6. **CI runs the stack.** A `compose` job builds both images, starts everything with the fake models, uploads a
   document, waits until it is ready, searches, asks, streams, reads both metrics endpoints, then starts the stack
   again and checks that the key was kept.

## Considered options

- **Pulling a published Switchyard image.** Cleaner, but it needs a registry and a release process for a portfolio
  project; building from a commit gives the same pinning without either.
- **A git submodule.** Pins the commit too, but every clone needs `--recursive`, and compose can build from a git URL
  directly.
- **Putting the key in an environment variable through compose.** The key would have to exist before compose
  starts, so someone would still make it by hand; and environment variables show up in `docker inspect`.
- **Letting the API make its own key at startup.** The API would then need Switchyard's admin key, which can create
  and revoke every key; only the one-shot `bootstrap` holds it.
- **Ollama inside compose.** Possible, but the models run on Colab in this project, and a CPU container would be too
  slow to be useful.

## Consequences

- The first `up` clones and builds Switchyard as well, which takes a few minutes; later builds use the cache.
- Ports 8700, 8710 and 8711 must be free: Switchyard's own compose and a Footnote started with `uv run` cannot run at
  the same time as the `app` profile.
- `docker compose down -v` deletes both databases and the key; the next `up` makes a new key.
- The fake models only prove that the pieces talk to each other. They score by shared words, so they say nothing
  about the quality of the answers.
