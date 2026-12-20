from datetime import timedelta
from typing import Annotated, Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from footnote.ingest.chunking import ChunkingOptions, Method
from footnote.retrieval.hybrid import Candidates
from footnote.retrieval.search import SearchMode, SearchOptions
from footnote.retrieval.vector import HnswOptions, IterativeScan
from footnote.worker.retries import RetryPolicy

Seconds = Annotated[float, Field(gt=0)]
LogLevel = Literal["debug", "info", "warning", "error"]


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FOOTNOTE_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://footnote:footnote@127.0.0.1:5460/footnote"


class Settings(DatabaseSettings):
    host: str = "127.0.0.1"
    port: int = Field(default=8710, ge=1, le=65535)
    log_level: LogLevel = "info"

    admin_key: SecretStr | None = Field(default=None, min_length=16)

    max_upload_bytes: int = Field(default=20 * 1024 * 1024, ge=1)

    switchyard_url: str = "http://127.0.0.1:8700/v1"
    switchyard_key: SecretStr = SecretStr("")
    embedding_model: str = "embed"
    query_instruction: str = "Given a question, retrieve passages that answer it"
    embedding_batch_size: int = Field(default=32, ge=1, le=256)
    model_timeout_seconds: float = Field(default=60.0, gt=0)

    worker_poll_seconds: float = Field(default=1.0, gt=0)
    worker_lease_seconds: int = Field(default=600, ge=1)
    retry_delays_seconds: list[Seconds] = Field(default_factory=lambda: [10.0, 60.0, 300.0])

    hnsw_ef_search: int = Field(default=100, ge=1, le=1000)
    hnsw_iterative_scan: IterativeScan = "relaxed_order"

    search_mode: SearchMode = "hybrid"
    search_vector_candidates: int = Field(default=40, ge=1, le=200)
    search_text_candidates: int = Field(default=40, ge=1, le=200)
    rrf_k: int = Field(default=60, ge=1)

    chunker: Method = "structured"
    chunk_target_tokens: int = 400
    chunk_max_tokens: int = 512
    chunk_overlap_tokens: int = 60

    @model_validator(mode="after")
    def check_chunk_sizes(self) -> Self:
        self.chunking()
        return self

    def chunking(self) -> ChunkingOptions:
        return ChunkingOptions(
            method=self.chunker,
            target_tokens=self.chunk_target_tokens,
            max_tokens=self.chunk_max_tokens,
            overlap_tokens=self.chunk_overlap_tokens,
        )

    def retries(self) -> RetryPolicy:
        return RetryPolicy(tuple(timedelta(seconds=delay) for delay in self.retry_delays_seconds))

    def hnsw(self) -> HnswOptions:
        return HnswOptions(ef_search=self.hnsw_ef_search, iterative_scan=self.hnsw_iterative_scan)

    def search(self) -> SearchOptions:
        candidates = Candidates(
            vector=self.search_vector_candidates,
            text=self.search_text_candidates,
            rrf_k=self.rrf_k,
        )
        return SearchOptions(mode=self.search_mode, candidates=candidates)
