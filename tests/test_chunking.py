import pytest

from footnote.ingest.chunking import Chunk, ChunkingOptions, chunk_pages, estimate_tokens
from footnote.ingest.readers import Page
from footnote.ingest.types import MARKDOWN, PDF, PLAIN_TEXT

STRUCTURED = ChunkingOptions()
SMALL = ChunkingOptions(target_tokens=40, max_tokens=60, overlap_tokens=10)
OVERLAPPING = ChunkingOptions(target_tokens=60, max_tokens=90, overlap_tokens=25)


def markdown(text: str, options: ChunkingOptions = STRUCTURED) -> list[Chunk]:
    return chunk_pages([Page(number=None, text=text)], MARKDOWN, options)


def sentence(number: int) -> str:
    return f"Sentence number {number} explains one small idea about locking."


def test_tokens_are_estimated_as_characters_over_three_rounded_up() -> None:
    assert estimate_tokens("") == 0
    assert estimate_tokens("abc") == 1
    assert estimate_tokens("abcd") == 2


def test_a_short_document_is_one_chunk() -> None:
    chunks = markdown("# Footnote\n\nAnswers with citations.")

    assert chunks == [
        Chunk(
            ordinal=0,
            text="# Footnote\n\nAnswers with citations.",
            token_count=estimate_tokens("# Footnote\n\nAnswers with citations."),
            page_from=None,
            page_to=None,
            heading_path="Footnote",
        )
    ]


def test_headings_build_a_path_and_chunks_do_not_cross_them() -> None:
    chunks = markdown(
        "# LedgerPay\n\nIntro.\n\n## Design\n\nOne.\n\n### Locking\n\nTwo.\n\n## Running\n\nThree."
    )

    assert [chunk.heading_path for chunk in chunks] == [
        "LedgerPay",
        "LedgerPay > Design",
        "LedgerPay > Design > Locking",
        "LedgerPay > Running",
    ]
    assert chunks[2].text == "### Locking\n\nTwo."


def test_a_heading_without_text_joins_the_next_section() -> None:
    chunks = markdown("# LedgerPay\n\n## Design\n\nThe body.")

    assert len(chunks) == 1
    assert chunks[0].text == "# LedgerPay\n\n## Design\n\nThe body."
    assert chunks[0].heading_path == "LedgerPay > Design"


def test_hash_signs_that_are_not_headings_stay_text() -> None:
    chunks = markdown("#hashtag is not a heading\n\n#   \n\nStill text.")

    assert len(chunks) == 1
    assert chunks[0].heading_path is None


def test_a_long_section_is_cut_near_the_target_and_never_over_the_maximum() -> None:
    text = "# Notes\n\n" + "\n\n".join(sentence(number) for number in range(40))

    chunks = markdown(text, SMALL)

    assert len(chunks) > 5
    assert all(chunk.token_count <= SMALL.max_tokens for chunk in chunks)
    assert all(chunk.heading_path == "Notes" for chunk in chunks)
    assert [chunk.ordinal for chunk in chunks] == list(range(len(chunks)))


def test_the_next_chunk_repeats_the_end_of_the_previous_one() -> None:
    text = "# Notes\n\n" + "\n\n".join(sentence(number) for number in range(12))

    first, second, *_ = markdown(text, OVERLAPPING)

    last_sentence = first.text.split("\n\n")[-1]
    assert second.text.startswith(last_sentence)
    assert estimate_tokens(last_sentence) <= 25


def test_a_paragraph_over_the_target_is_split_between_sentences() -> None:
    paragraph = " ".join(sentence(number) for number in range(10))

    chunks = markdown(paragraph, SMALL)

    assert len(chunks) > 1
    assert all(chunk.text.endswith(".") for chunk in chunks)
    assert all(chunk.token_count <= SMALL.max_tokens for chunk in chunks)


def test_a_long_list_or_table_is_split_between_lines() -> None:
    rows = "\n".join(
        f"| term{number} | Meaning number {number}. More words. |" for number in range(30)
    )

    chunks = markdown(f"# Glossary\n\n{rows}", SMALL)

    assert len(chunks) > 1
    for chunk in chunks:
        body = chunk.text.removeprefix("# Glossary\n\n")
        assert all(line.startswith("| term") for line in body.split("\n") if line)


def test_a_sentence_longer_than_the_target_is_split_between_words() -> None:
    words = " ".join(f"word{number}" for number in range(200))

    chunks = markdown(words, SMALL)

    assert len(chunks) > 1
    assert all(chunk.token_count <= SMALL.max_tokens for chunk in chunks)
    rebuilt = set(" ".join(chunk.text for chunk in chunks).split())
    assert rebuilt == set(words.split())


def test_a_code_block_is_never_split_and_its_hash_lines_are_not_headings() -> None:
    code = "```bash\n# start the database\n" + "docker compose up -d\n" * 40 + "```"
    text = f"# Run\n\nStart it:\n\n{code}\n\nThen check it."

    chunks = markdown(text, SMALL)

    code_chunks = [chunk for chunk in chunks if "```bash" in chunk.text]
    assert len(code_chunks) == 1
    assert code in code_chunks[0].text
    assert code_chunks[0].token_count > SMALL.max_tokens
    assert all(chunk.heading_path == "Run" for chunk in chunks)


def test_an_unclosed_code_block_runs_to_the_end() -> None:
    chunks = markdown("# Run\n\n```\n# not a heading\ncode")

    assert len(chunks) == 1
    assert chunks[0].heading_path == "Run"


def test_plain_text_has_no_headings() -> None:
    chunks = chunk_pages(
        [Page(number=None, text="# not a heading\n\ntext")], PLAIN_TEXT, STRUCTURED
    )

    assert [chunk.heading_path for chunk in chunks] == [None]


def test_pdf_chunks_keep_their_page_numbers_and_may_span_pages() -> None:
    pages = [
        Page(number=1, text="Short first page."),
        Page(number=2, text="Short second page."),
        Page(number=3, text=" ".join(sentence(number) for number in range(10))),
    ]

    chunks = chunk_pages(pages, PDF, SMALL)

    assert chunks[0].page_from == 1
    assert chunks[0].page_to is not None
    assert chunks[0].page_to > 1
    assert all(chunk.heading_path is None for chunk in chunks)
    assert chunks[-1].page_from == chunks[-1].page_to == 3


def test_empty_pages_make_no_chunks() -> None:
    assert chunk_pages([Page(number=1, text="  \n\n ")], PDF, STRUCTURED) == []


def test_the_fixed_method_cuts_every_target_without_looking() -> None:
    options = ChunkingOptions(method="fixed", target_tokens=10, max_tokens=10, overlap_tokens=2)
    text = "abcdefghij" * 9

    chunks = chunk_pages([Page(number=None, text=text)], MARKDOWN, options)

    assert [len(chunk.text) for chunk in chunks] == [30, 30, 30, 18]
    assert chunks[1].text.startswith(chunks[0].text[-6:])
    assert all(chunk.heading_path is None for chunk in chunks)


def test_the_fixed_method_knows_which_pages_a_window_covers() -> None:
    options = ChunkingOptions(method="fixed", target_tokens=10, max_tokens=10, overlap_tokens=0)
    pages = [Page(number=1, text="a" * 20), Page(number=2, text="b" * 20)]

    chunks = chunk_pages(pages, PDF, options)

    assert [(chunk.page_from, chunk.page_to) for chunk in chunks] == [(1, 2), (2, 2)]


@pytest.mark.parametrize(
    ("target", "maximum", "overlap"), [(400, 300, 60), (400, 512, 400), (0, 512, 0), (400, 512, -1)]
)
def test_sizes_must_make_sense(target: int, maximum: int, overlap: int) -> None:
    with pytest.raises(ValueError):
        ChunkingOptions(target_tokens=target, max_tokens=maximum, overlap_tokens=overlap)
