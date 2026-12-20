from typing import Literal
from wsgiref.simple_server import WSGIServer

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    PlatformCollector,
    ProcessCollector,
    start_http_server,
)

from footnote.answer.prompt import NOT_FOUND
from footnote.answer.result import Answer
from footnote.retrieval.search import SearchResult

Endpoint = Literal["search", "query"]
ModelKind = Literal["embed", "rerank", "chat"]
AnswerEnd = Literal["grounded", "ungrounded", "not_found", "failed", "abandoned"]
WorkResult = Literal["ready", "retry", "failed", "dropped"]

ENDPOINTS: tuple[Endpoint, ...] = ("search", "query")
MODES = ("hybrid", "vector", "text")
MODEL_KINDS: tuple[ModelKind, ...] = ("embed", "rerank", "chat")
ANSWER_ENDS: tuple[AnswerEnd, ...] = ("grounded", "ungrounded", "not_found", "failed", "abandoned")
WORK_RESULTS: tuple[WorkResult, ...] = ("ready", "retry", "failed", "dropped")
STATUSES = ("queued", "processing", "ready", "failed")
SEARCH_STAGES = ("embed", "search", "rerank")
ANSWER_STAGES = ("first_token", "answer", "total")
STAGE_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0, 120.0)
PROCESSING_BUCKETS = (0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0, 120.0, 300.0, 600.0)


def new_registry() -> CollectorRegistry:
    registry = CollectorRegistry()
    ProcessCollector(registry=registry)
    PlatformCollector(registry=registry)
    return registry


def flag(value: bool) -> str:
    return "true" if value else "false"


def answer_end(answer: Answer) -> AnswerEnd:
    if answer.text == NOT_FOUND:
        return "not_found"
    return "grounded" if answer.grounded else "ungrounded"


class ApiMetrics:
    def __init__(self) -> None:
        self.registry = new_registry()
        self.searches = Counter(
            "footnote_searches",
            "Searches by endpoint, mode and whether the reranker ordered the results.",
            ["endpoint", "mode", "reranked"],
            registry=self.registry,
        )
        self.stage = Histogram(
            "footnote_stage_seconds",
            "Time of each stage of a search or an answer.",
            ["endpoint", "stage"],
            buckets=STAGE_BUCKETS,
            registry=self.registry,
        )
        self.model_errors = Counter(
            "footnote_model_errors",
            "Failed calls to Switchyard; a failed rerank keeps the fused order.",
            ["model"],
            registry=self.registry,
        )
        self.answers = Counter(
            "footnote_answers",
            "Answers by how they ended.",
            ["result"],
            registry=self.registry,
        )
        self.citations = Counter(
            "footnote_citations",
            "Citations in answers, valid or dropped because they named no given source.",
            ["kind"],
            registry=self.registry,
        )
        self.tokens = Counter(
            "footnote_answer_tokens",
            "Prompt and completion tokens of answers.",
            ["direction"],
            registry=self.registry,
        )
        self.documents = Gauge(
            "footnote_documents",
            "Documents by status, read from the database at every scrape.",
            ["status"],
            registry=self.registry,
        )
        self.oldest_due = Gauge(
            "footnote_queue_oldest_due_seconds",
            "How long the oldest queued document that is due has waited for a worker.",
            registry=self.registry,
        )
        self.database_up = Gauge(
            "footnote_database_up",
            "1 when the last scrape could read the database.",
            registry=self.registry,
        )
        self.start_at_zero()

    def start_at_zero(self) -> None:
        for endpoint in ENDPOINTS:
            for mode in MODES:
                for reranked in (True, False):
                    self.searches.labels(endpoint, mode, flag(reranked))
            for stage in SEARCH_STAGES:
                self.stage.labels(endpoint, stage)
        for stage in ANSWER_STAGES:
            self.stage.labels("query", stage)
        for model in MODEL_KINDS:
            self.model_errors.labels(model)
        for end in ANSWER_ENDS:
            self.answers.labels(end)
        for kind in ("valid", "dropped"):
            self.citations.labels(kind)
        for direction in ("prompt", "completion"):
            self.tokens.labels(direction)
        for status in STATUSES:
            self.documents.labels(status)

    def searched(self, endpoint: Endpoint, result: SearchResult) -> None:
        self.searches.labels(endpoint, result.mode, flag(result.reranked)).inc()
        if result.mode != "text":
            self.stage.labels(endpoint, "embed").observe(result.embed_ms / 1000)
        self.stage.labels(endpoint, "search").observe(result.search_ms / 1000)
        if result.rerank_model is not None:
            self.stage.labels(endpoint, "rerank").observe(result.rerank_ms / 1000)
        if result.rerank_failed:
            self.model_errors.labels("rerank").inc()

    def model_failed(self, model: ModelKind) -> None:
        self.model_errors.labels(model).inc()

    def answered(self, answer: Answer) -> None:
        self.answers.labels(answer_end(answer)).inc()
        self.citations.labels("valid").inc(len(answer.citations))
        self.citations.labels("dropped").inc(answer.dropped_citations)
        if answer.completion is not None:
            self.tokens.labels("prompt").inc(answer.completion.prompt_tokens)
            self.tokens.labels("completion").inc(answer.completion.completion_tokens)
        for stage in ANSWER_STAGES:
            milliseconds = answer.timings_ms.get(stage)
            if milliseconds is not None and (stage != "answer" or answer.completion):
                self.stage.labels("query", stage).observe(milliseconds / 1000)

    def failed(self) -> None:
        self.answers.labels("failed").inc()
        self.model_errors.labels("chat").inc()

    def abandoned(self) -> None:
        self.answers.labels("abandoned").inc()

    def queue(self, counts: dict[str, int], oldest_due_seconds: float) -> None:
        for status in STATUSES:
            self.documents.labels(status).set(counts.get(status, 0))
        self.oldest_due.set(oldest_due_seconds)
        self.database_up.set(1)


class WorkerMetrics:
    def __init__(self) -> None:
        self.registry = new_registry()
        self.processed = Counter(
            "footnote_documents_processed",
            "Documents a worker finished: ready, retry later, failed, or dropped because the "
            "document changed meanwhile.",
            ["result"],
            registry=self.registry,
        )
        self.processing = Histogram(
            "footnote_processing_seconds",
            "Time from claiming a document to its result.",
            ["result"],
            buckets=PROCESSING_BUCKETS,
            registry=self.registry,
        )
        self.chunks = Counter(
            "footnote_chunks_embedded",
            "Chunks embedded and stored.",
            registry=self.registry,
        )
        self.embedding = Histogram(
            "footnote_embedding_batch_seconds",
            "Time of one embedding request to Switchyard.",
            buckets=STAGE_BUCKETS,
            registry=self.registry,
        )
        for result in WORK_RESULTS:
            self.processed.labels(result)
            self.processing.labels(result)

    def finished(self, result: WorkResult, seconds: float) -> None:
        self.processed.labels(result).inc()
        self.processing.labels(result).observe(seconds)


def serve_metrics(registry: CollectorRegistry, host: str, port: int) -> WSGIServer:
    server, _ = start_http_server(port, addr=host, registry=registry)
    return server
