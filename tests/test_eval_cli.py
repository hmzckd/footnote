import pytest

from footnote.config import Settings
from footnote.eval.__main__ import parse_args


def settings() -> Settings:
    return Settings(_env_file=None, port=8710)


def test_the_defaults_measure_every_variant_against_the_local_api() -> None:
    args = parse_args(["search"], settings())

    assert args.url == "http://127.0.0.1:8710"
    assert [variant.name for variant in args.variants] == [
        "vector",
        "text",
        "hybrid",
        "hybrid+rerank",
    ]
    assert (args.top_k, args.judge, args.label) == (10, "none", "local")


def test_variants_can_be_chosen() -> None:
    args = parse_args(["search", "--variants", "hybrid, hybrid+rerank"], settings())

    assert [variant.name for variant in args.variants] == ["hybrid", "hybrid+rerank"]


@pytest.mark.parametrize(
    "argv",
    [
        ["search", "--variants", "bm25"],
        ["search", "--variants", ""],
        ["search", "--label", "Colab T4"],
        ["search", "--top-k", "4"],
        ["grade"],
    ],
)
def test_wrong_arguments_stop_the_command(argv: list[str]) -> None:
    with pytest.raises(SystemExit):
        parse_args(argv, settings())
