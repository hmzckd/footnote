import json
import re
from pathlib import Path

from footnote.metrics import ApiMetrics, WorkerMetrics

ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = ROOT / "deploy" / "grafana" / "dashboards" / "footnote.json"
NAME = re.compile(r"\bfootnote_[a-z_]+")


def published() -> set[str]:
    names: set[str] = set()
    for metrics in (ApiMetrics(), WorkerMetrics()):
        for family in metrics.registry.collect():
            names.update(sample.name for sample in family.samples)
    return names


def queries() -> list[str]:
    dashboard = json.loads(DASHBOARD.read_text())
    return [
        target["expr"]
        for panel in dashboard["panels"]
        for target in panel.get("targets", [])
        if "expr" in target
    ]


def test_every_footnote_metric_on_the_dashboard_exists() -> None:
    names = published()
    used = {name for expr in queries() for name in NAME.findall(expr)}

    assert used
    assert used - names == set()


def test_panel_ids_are_unique_and_every_panel_has_a_place() -> None:
    panels = json.loads(DASHBOARD.read_text())["panels"]

    assert len({panel["id"] for panel in panels}) == len(panels)
    assert all({"x", "y", "w", "h"} <= set(panel["gridPos"]) for panel in panels)
