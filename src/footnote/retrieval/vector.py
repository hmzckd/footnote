from dataclasses import dataclass
from typing import Literal

from sqlalchemy import text

IterativeScan = Literal["off", "strict_order", "relaxed_order"]

HNSW_SETTINGS = text(
    "SELECT set_config('hnsw.ef_search', :ef_search, true), "
    "set_config('hnsw.iterative_scan', :iterative_scan, true)"
)


@dataclass(frozen=True)
class HnswOptions:
    ef_search: int = 100
    iterative_scan: IterativeScan = "relaxed_order"
