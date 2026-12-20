import json
import re
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parents[1]
NOTEBOOK = ROOT / "colab" / "footnote-colab.ipynb"


def code_cells() -> list[dict[str, Any]]:
    cells: list[dict[str, Any]] = json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]
    return [cell for cell in cells if cell["cell_type"] == "code"]


def source() -> str:
    return "\n".join("".join(cell["source"]) for cell in code_cells())


@pytest.mark.parametrize("index", range(len(code_cells())))
def test_every_code_cell_compiles(index: int) -> None:
    compile("".join(code_cells()[index]["source"]), f"{NOTEBOOK.name} cell {index}", "exec")


def test_the_notebook_is_saved_without_outputs() -> None:
    for cell in code_cells():
        assert cell["outputs"] == []
        assert cell["execution_count"] is None


def test_the_notebook_runs_the_switchyard_commit_that_compose_builds() -> None:
    compose = (ROOT / "compose.yaml").read_text()
    pinned = re.search(r"switchyard\.git#([0-9a-f]{40})", compose)

    assert pinned is not None
    assert f'SWITCHYARD_COMMIT = "{pinned.group(1)}"' in source()


def test_the_notebook_uses_the_models_switchyard_routes_to() -> None:
    text = source()

    for model in ("qwen3-embedding:0.6b", "qwen3:8b", "bge-reranker-v2-m3"):
        assert model in text
