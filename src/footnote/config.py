from datetime import timedelta
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from footnote.answer.answerer import AnswerOptions
from footnote.ingest.chunking import ChunkingOptions, Method
from footnote.retrieval.hybrid import Candidates
from footnote.retrieval.search import SearchMode, SearchOptions, Threshold
from footnote.retrieval.vector import HnswOptions, IterativeScan
from footnote.worker.retries import RetryPolicy

Seconds = Annotated[float, Field(gt=0)]
LogLevel = Literal["debug", "info", "warning", "error"]


class KeyFileMissing(Exception):
    pass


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
    switchyard_key_file: Path | None = None
    embedding_model: str = "embed"
    query_instruction: str = ""
    embedding_batch_size: int = Field(default=32, ge=1, le=256)
    model_timeout_seconds: float = Field(default=60.0, gt=0)

    worker_poll_seconds: float = Field(default=1.0, gt=0)
    worker_lease_seconds: int = Field(default=600, ge=1)
    retry_delays_seconds: list[Seconds] = Field(default_factory=lambda: [10.0, 60.0, 300.0])
    worker_metrics_port: int = Field(default=8711, ge=0, le=65535)

    hnsw_ef_search: int = Field(default=100, ge=1, le=1000)
    hnsw_iterative_scan: IterativeScan = "relaxed_order"

    search_mode: SearchMode = "hybrid"
    search_vector_candidates: int = Field(default=40, ge=1, le=200)
    search_text_candidates: int = Field(default=40, ge=1, le=200)
    rrf_k: int = Field(default=60, ge=1)

    rerank_model: str = "rerank"
    rerank_candidates: int = Field(default=30, ge=1, le=100)
    rerank_timeout_seconds: float = Field(default=10.0, gt=0)
    min_rerank_score: float = Field(default=0.2, ge=0, le=1)
    max_vector_distance: float = Field(default=0.55, ge=0, le=2)

    chat_model: str = "chat-smart"
    answer_sources: int = Field(default=5, ge=1, le=20)
    answer_max_tokens: int = Field(default=700, ge=1, le=8000)
    answer_temperature: float = Field(default=0.0, ge=0, le=2)
    answer_repeat_rules: bool = True

    chunker: Method = "structured"
    chunk_target_tokens: int = 400
    chunk_max_tokens: int = 512
    chunk_overlap_tokens: int = 60

    @field_validator("admin_key", mode="before")
    @classmethod
    def empty_admin_key_is_none(cls, value: object) -> object:
        return None if value == "" else value

    @model_validator(mode="after")
    def check_chunk_sizes(self) -> Self:
        self.chunking()
        return self

    @model_validator(mode="after")
    def check_one_switchyard_key(self) -> Self:
        if self.switchyard_key_file is not None and self.switchyard_key.get_secret_value():
            raise ValueError(
                "set FOOTNOTE_SWITCHYARD_KEY or FOOTNOTE_SWITCHYARD_KEY_FILE, not both"
            )
        return self

    def switchyard_api_key(self) -> str:
        if self.switchyard_key_file is None:
            return self.switchyard_key.get_secret_value()
        try:
            return self.switchyard_key_file.read_text().strip()
        except FileNotFoundError:
            path = self.switchyard_key_file
            raise KeyFileMissing(
                f"FOOTNOTE_SWITCHYARD_KEY_FILE names {path}, which does not exist"
            ) from None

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
        threshold = Threshold(
            min_rerank_score=self.min_rerank_score,
            max_vector_distance=self.max_vector_distance,
        )
        return SearchOptions(
            mode=self.search_mode,
            candidates=candidates,
            rerank_candidates=self.rerank_candidates,
            threshold=threshold,
        )

    def answering(self) -> AnswerOptions:
        return AnswerOptions(
            sources=self.answer_sources,
            max_tokens=self.answer_max_tokens,
            temperature=self.answer_temperature,
            repeat_rules=self.answer_repeat_rules,
        )
