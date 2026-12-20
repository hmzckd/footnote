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
| **Query instruction** | A short task description Qwen3-Embedding puts before a question (`Instruct: ...\nQuery:...`) and not before documents, so questions and passages meet in the same space. |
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
| **Server-sent events (SSE)** | A one-way stream over plain HTTP: the server writes `event:` and `data:` lines, a blank line ends each event. Footnote sends `sources`, `delta`, `done` and `error`. |
| **Time to first token** | How long the user waits before the first word appears: `timings_ms.first_token`, measured from the start of the request. |
| **Graceful degradation** | Working with less instead of failing when an optional part is down: without the reranker Footnote still searches, in the fused order. |
| **Stemming** | Cutting a word to its root so that forms match each other: `pending`, `pend` and `pends` all become `pend`. |
| **Reranking** | Scoring each candidate chunk against the question with a model that reads both together, then keeping the best few. |
| **Citation** | A `[n]` marker in an answer that points to the chunk the sentence came from. |
| **Grounded answer** | An answer whose statements come from the cited chunks and not from the model's own memory. |
| **Switchyard** | The LLM gateway that every model call goes through. |
| **Token** | The unit models read and write. A word is usually one to three tokens. |
| **Problem details** | The error format of RFC 9457: a JSON body with `type`, `title`, `status`, `detail` and Footnote's own `code`. |
