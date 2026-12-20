# 9. Count what each question and document costs in Prometheus metrics

Date: 2026-12-20

## Status

Accepted

## Context

The evaluation (ADR 0008) says how good the answers are on a fixed set. It does not say what happens in use: how
long people wait and in which stage, how often Footnote answers "I could not find this", how often the model cites a
source it was not given, whether the reranker keeps failing, or whether documents pile up in the queue. Footnote has
two processes, the API and the worker, and the queue lives in PostgreSQL. Switchyard already publishes Prometheus
metrics and runs Prometheus and Grafana (Switchyard ADR 0006).

## Decision

1. **Prometheus metrics with `prometheus-client`**, one registry per process object (`ApiMetrics`, `WorkerMetrics`)
   instead of the library's global one, so every test starts from zero and two apps in one test do not share
   counters.
2. **The API counts per request:** searches by endpoint, mode and whether they were reranked; the time of every stage
   (`embed`, `search`, `rerank`, and for `/query` also `first_token`, `answer`, `total`) as histograms; answers by how
   they ended (`grounded`, `ungrounded`, `not_found`, `failed`, `abandoned`); valid and dropped citations; prompt and
   completion tokens; failed Switchyard calls by model. A failed rerank is a model error even though the search goes
   on with the fused order.
3. **Abandoned streams are counted in the response generator's `finally`.** An answer that reached `done` or `error`
   has ended; any other exit (the client left, the server cancelled the generator) is `abandoned`. Such an answer is
   not stored (ADR 0007), so the metric is the only trace of it.
4. **The queue is read from PostgreSQL at every scrape:** documents by status and how long the oldest due document
   has waited. The table is the queue, so it is always right, and no background task has to keep a copy. If the
   database does not answer, `/metrics` still answers with `footnote_database_up 0` and the last known values.
5. **The worker serves its own `/metrics`** on port 8711 (`FOOTNOTE_WORKER_METRICS_PORT`, 0 turns it off) from a
   small HTTP server thread: documents finished by result (`ready`, `retry`, `failed`, `dropped`), processing time
   from claim to result, chunks embedded and the time of each embedding request.
6. **No collection, document or question in the labels.** Each label value is a new time series; collections keep
   growing. Per-collection detail is in the `queries` table, and the dashboard reads the last questions from there.
7. **Every series starts at 0** when the process starts, as in Switchyard, so `rate()` sees the first request.
8. **Footnote's compose file runs its own Prometheus (9096) and Grafana (3011).** Prometheus scrapes the API, the worker
   and Switchyard; the Footnote dashboard has one Switchyard panel (request time by alias) to compare the gateway's
   view with Footnote's stages. Switchyard's dashboard stays in its own repository.

## Considered options

- **OpenTelemetry metrics.** A standard API, but it needs an SDK and an exporter or a collector, and the data would end
  in Prometheus anyway.
- **A Pushgateway for the worker.** Meant for short batch jobs; a long-running worker that can be scraped does not
  need it, and pushed values outlive a dead worker.
- **Keeping the queue counts in gauges that the worker updates.** Several workers would overwrite each other, and a
  stopped worker would leave stale numbers.
- **Averages instead of histograms.** One slow cold start hides in an average; a p95 shows it.

## Consequences

- Two ports to keep private and to scrape; several workers on one machine each need their own port.
- Every scrape runs two small queries over `documents`; at our size that is nothing, with millions of documents it
  would need a cheaper count.
- Percentiles are estimated from the buckets (5 ms to 120 s for stages), so they are as precise as the buckets.
- The dashboard's ungrounded share and "don't know" share are only as good as their definitions: an answer that cites
  the wrong source still counts as grounded. The evaluation's faithfulness score covers that.
