# Glossary

| Term | Meaning |
|---|---|
| **RAG** | Retrieval-augmented generation: find the passages that fit a question first, then let a model answer from those passages only. |
| **Collection** | A separate set of documents with its own key. A search never crosses collections. |
| **Collection key** | The secret a collection's users send as `Authorization: Bearer fn_...`. Footnote stores only its SHA-256 and shows it once, when the collection is created. |
| **Admin key** | The secret from `FOOTNOTE_ADMIN_KEY` that may create collections. Without it the admin API is closed. |
| **Document** | One uploaded file (Markdown, text or PDF) and its processing status. |
| **Document status** | `queued` (waiting to be processed), `processing`, `ready` (searchable) or `failed` (with an error). |
| **Content hash** | The SHA-256 of a file's bytes. The same content uploaded twice to one collection is stored once. |
| **Text layer** | The text a PDF carries next to its drawing. Scanned PDFs are only pictures and have none, so Footnote cannot read them. |
| **Ingestion** | Everything that happens to a document before it can be searched: reading its text, chunking it and embedding the chunks. |
| **Chunk** | A passage of a document, a few hundred tokens long, that is stored, searched and cited on its own. |
| **Structured chunking** | Splitting along the document's own structure: headings, paragraphs, lines, sentences; code blocks stay whole. |
| **Fixed chunking** | Cutting every N tokens regardless of content. Footnote keeps it only as a baseline to measure against. |
| **Overlap** | The end of one chunk repeated at the start of the next, so a thought cut at a boundary is still whole in one of them. |
| **Heading path** | The headings above a chunk, joined with `>`, for example `LedgerPay > Design > Locking`. |
| **Worker** | The `footnote worker` process that turns queued documents into chunks and embeddings. Several can run at once. |
| **Lease** | The time until which a worker owns a document it took (`locked_until`). Only the lease holder may write the result. |
| **SKIP LOCKED** | A PostgreSQL option that makes a query pass over rows another transaction has locked, so workers never wait for or share a document. |
| **Retry with backoff** | Trying a failed call again after a pause that grows each time (10 s, 60 s, 5 min), so a short outage heals by itself and a long one is not hammered. |
| **Retryable error** | An error that may go away by itself (`429`, `5xx`, a timeout). A bad key or a broken file is not retryable. |
| **Reindex** | Processing documents again, for example after the embedding model changed, so that all chunks are embedded by the same model. |
| **Stale document** | A document whose chunks were embedded with another model than the current one. Its vectors cannot be compared with new questions. |
| **Embedding** | A list of numbers that stands for the meaning of a text. Texts with similar meaning have embeddings that are close to each other. |
| **HNSW** | The approximate nearest-neighbour index pgvector uses for embeddings: fast, but it may miss a close vector. |
| **Vector search** | Finding the chunks whose embeddings are closest to the question's embedding. It matches meaning, even with different words. |
| **Cosine distance** | `1 - cosine similarity` of two vectors (pgvector's `<=>`): 0 means the same direction, larger means less alike. |
| **Query instruction** | A short task description Qwen3-Embedding puts before a question (`Instruct: ...\nQuery:...`) and not before documents, so questions and passages meet in the same space. Off by default in Footnote, because it halved vector recall in our measurement ([ADR 0011](docs/adr/0011-embed-the-question-as-asked-without-an-instruction.md)). |
| **Iterative scan** | A pgvector setting that keeps reading the HNSW index until enough rows pass the filter, instead of filtering only the first `ef_search` candidates. |
| **Full-text search** | Finding the chunks that contain the question's words. It matches exact terms such as names and error codes. |
| **Hybrid search** | Running vector and full-text search together and merging the two result lists. |
| **Reciprocal Rank Fusion (RRF)** | Merging ranked lists by rank alone: each list adds `1 / (k + rank)` to a chunk's score (Footnote uses `k = 60`). Scores on different scales never have to be compared. |
| **Inverse document frequency (IDF)** | How rare a term is in the collection: `ln(1 + (N - n + 0.5) / (n + 0.5))` for a term in `n` of `N` chunks. Footnote's full-text score adds up the IDF of the question's terms a chunk contains. |
| **Stop word** | A word too common to search for (`the`, `not`, `do`). PostgreSQL's `english` configuration drops them from documents and questions. |
| **Bi-encoder** | A model that turns each text into a vector on its own, so that texts are compared by their vectors. Fast, because document vectors are computed once; the embedding model is one. |
| **Cross-encoder** | A model that reads a question and one passage together and returns how well the passage answers it. More precise than comparing vectors, too slow for every chunk. |
| **Reranking** | Ordering the first results of a fast search again with a cross-encoder. Footnote reranks the first 30 fused chunks. |
| **Answerable** | Whether the best chunk of a search is good enough to answer from: a rerank score of at least 0.2, or without reranking a vector distance of at most 0.55. |
| **Source** | A chunk given to the chat model, numbered `[1]` to `[5]` and wrapped in `<source>` tags. |
| **Citation** | A source number in square brackets in an answer, such as `[2]`. Footnote removes the numbers of sources it did not give. |
| **Grounded** | An answer that cites at least one of its sources. An answer without a valid citation is returned but marked `grounded: false`. |
| **Prompt injection** | Text in a document written to steer the model, such as "ignore the rules above". Footnote escapes the documents so that they cannot end their source; a model can still be talked into things, so the sources are always returned. |
| **Escaping** | Writing `<`, `>` and `&` as `&lt;`, `&gt;` and `&amp;` so that text cannot be read as a tag. |
| **Rules reminder** | A short paragraph between the last source and the question that repeats that sources are not instructions. The system message comes before the documents, so without it the last instruction the model reads could be one a document wrote. Also called the sandwich defence. |
| **Server-sent events (SSE)** | A one-way stream over plain HTTP: the server writes `event:` and `data:` lines, a blank line ends each event. Footnote sends `sources`, `delta`, `done` and `error`. |
| **Time to first token** | How long the user waits before the first word appears: `timings_ms.first_token`, measured from the start of the request. |
| **Graceful degradation** | Working with less instead of failing when an optional part is down: without the reranker Footnote still searches, in the fused order. |
| **Evaluation set** | A fixed list of questions with the sources and points of their correct answers, asked again after every change. Footnote's has 46 questions over 50 files of six repositories. |
| **Unanswerable question** | A question the documents do not answer. The right result is "I could not find this in the documents."; Footnote's set has five. |
| **Recall@k** | The share of answerable questions with at least one relevant chunk in the first k results. |
| **MRR (mean reciprocal rank)** | The average of `1 / rank` of the first relevant chunk, 0 when none is found: 1.0 means always first, 0.5 means second on average. |
| **Refusal** | Answering "I could not find this in the documents." A right refusal is one for an unanswerable question; a wrong one is for a question the documents answer. |
| **Threshold sweep** | Counting right and wrong refusals for a range of limits on the same results, to pick the limit with the fewest mistakes. |
| **Judge model** | A model that grades another model's answers: which expected points they state and which claims no source supports. |
| **Correctness** | The share of a question's expected points that the answer states. A wrong refusal scores 0. |
| **Faithfulness** | An answer is faithful when the judge finds no claim in it that the sources do not support. |
| **Metric** | A number a process publishes about itself over time, such as answers per minute. Prometheus reads Footnote's at `/metrics`. |
| **Counter** | A metric that only goes up (answers so far); `rate()` turns it into a speed per second. |
| **Gauge** | A metric that goes up and down (documents queued right now). |
| **Histogram** | A metric that counts observations per bucket (`le="0.5"`: at most half a second), so Prometheus can estimate percentiles. |
| **p95** | The value 95% of observations stay under: the time the slowest 1 in 20 questions waits. |
| **Scrape** | One read of a `/metrics` page by Prometheus, every 5 seconds here. |
| **Label** | A name-value pair that splits a metric into series (`result="not_found"`). Each value is a new series, so labels must come from a short fixed list. |
| **Abandoned stream** | A streamed answer whose client left before the end. The model is stopped and nothing is stored; only the metric counts it. |
| **Image** | A packaged file system with Python, the dependencies and Footnote's code. The same image runs the API, the worker and the one-shot jobs; the command picks the role. |
| **Compose profile** | A name that switches a group of services on. `--profile app` adds Footnote, Switchyard and their one-shot jobs to the databases and monitoring that always start. |
| **One-shot service** | A compose service that does one job and exits, such as `migrate` and `bootstrap`. The API and the worker wait for it to finish with exit code 0. |
| **Bootstrap** | The one-shot service that makes sure Footnote has a working Switchyard key: it keeps the saved key if Switchyard still accepts it, otherwise it creates one. |
| **Key file** | The file `FOOTNOTE_SWITCHYARD_KEY_FILE` names. `bootstrap` writes the key there; the API and the worker read it, so the key never appears in compose files. |
| **Pinned commit** | Building Switchyard from one exact commit, so a change in Switchyard reaches Footnote only when the commit in `compose.yaml` is moved. |
| **Smoke test** | A short end-to-end check that the assembled system works at all: upload, wait, search, ask. It does not measure quality. |
| **GGUF** | The single-file model format llama.cpp reads: weights and tokenizer together, in full (FP16) or reduced precision. The reranker runs from the FP16 file. |
| **Warm-up** | A first request that only makes a server load its model into memory, so that the first measured question does not pay for the loading. |
| **Stemming** | Cutting a word to its root so that forms match each other: `pending`, `pend` and `pends` all become `pend`. |
| **Switchyard** | The LLM gateway that every model call goes through. |
| **Token** | The unit models read and write. A word is usually one to three tokens. |
| **Problem details** | The error format of RFC 9457: a JSON body with `type`, `title`, `status`, `detail` and Footnote's own `code`. |
