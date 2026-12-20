from footnote.retrieval.search import query_text


def test_the_question_follows_the_instruction_in_the_qwen3_format() -> None:
    assert query_text("How are orders locked?", "Given a question, retrieve passages") == (
        "Instruct: Given a question, retrieve passages\nQuery:How are orders locked?"
    )


def test_an_empty_instruction_sends_the_question_alone() -> None:
    assert query_text("How are orders locked?", "") == "How are orders locked?"
