import re
from dataclasses import dataclass

CITATION = re.compile(r"(?P<space>[ \t]*)(?<!\w)\[\s*(?P<numbers>\d+(?:\s*,\s*\d+)*)\s*\]")
SEPARATOR = re.compile(r"\s*,\s*")


@dataclass(frozen=True)
class CheckedAnswer:
    text: str
    citations: list[int]
    dropped: int


def check_citations(text: str, source_count: int) -> CheckedAnswer:
    cited: list[int] = []
    dropped = 0

    def keep_valid(match: re.Match[str]) -> str:
        nonlocal dropped
        numbers = [int(number) for number in SEPARATOR.split(match["numbers"])]
        valid = list(dict.fromkeys(number for number in numbers if 1 <= number <= source_count))
        dropped += sum(1 for number in numbers if not 1 <= number <= source_count)
        cited.extend(number for number in valid if number not in cited)
        if not valid:
            return ""
        return f"{match['space']}[{', '.join(str(number) for number in valid)}]"

    cleaned = CITATION.sub(keep_valid, text)
    return CheckedAnswer(text=cleaned, citations=cited, dropped=dropped)
