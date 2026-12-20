import pytest

from footnote.answer.citations import check_citations


def test_valid_citations_are_kept_in_the_order_they_first_appear() -> None:
    checked = check_citations("Orders are locked [2]. Payments retry [1][2].", source_count=3)

    assert checked.text == "Orders are locked [2]. Payments retry [1][2]."
    assert checked.citations == [2, 1]
    assert checked.dropped == 0


@pytest.mark.parametrize(
    ("answer", "cleaned", "citations", "dropped"),
    [
        ("Orders are locked [7].", "Orders are locked.", [], 1),
        ("Orders are locked [1][7].", "Orders are locked [1].", [1], 1),
        ("Orders are locked [1, 7].", "Orders are locked [1].", [1], 1),
        ("Orders are locked [0] and retried [3].", "Orders are locked and retried [3].", [3], 1),
        ("Locked [ 2 , 9 , 2 ].", "Locked [2].", [2], 1),
    ],
)
def test_numbers_of_sources_that_were_not_given_are_dropped_and_counted(
    answer: str, cleaned: str, citations: list[int], dropped: int
) -> None:
    checked = check_citations(answer, source_count=3)

    assert (checked.text, checked.citations, checked.dropped) == (cleaned, citations, dropped)


@pytest.mark.parametrize(
    "answer",
    [
        "Read items[0] first.",
        "See [the docs](https://example.com).",
        "Use [x] as a flag.",
        "No references.",
    ],
)
def test_brackets_that_are_not_citations_are_left_alone(answer: str) -> None:
    checked = check_citations(answer, source_count=3)

    assert (checked.text, checked.citations, checked.dropped) == (answer, [], 0)
