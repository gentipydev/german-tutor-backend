"""Small things the checks do with words and times."""

import re

_WORD = re.compile(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*")
_SENTENCE = re.compile(r"[^.!?…]+[.!?…]*")
_QUOTED = re.compile(r"„[^“”\"]*[“”\"]|“[^”]*”|\"[^\"]*\"|»[^«]*«")


def words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def sentences(text: str) -> list[str]:
    return [s for part in _SENTENCE.findall(text) if words(s := part.strip())]


def unquoted(text: str) -> str:
    """Without what is said in quotation marks: an example, or the learner's own words."""
    return _QUOTED.sub(" … ", text)


def shared_run(a: list[str], b: list[str]) -> int:
    """How many words in a row the two have in common, at most."""
    best, row = 0, [0] * (len(b) + 1)
    for x in a:
        before = 0
        for j, y in enumerate(b, 1):
            row[j], before = (before + 1 if x == y else 0), row[j]
            best = max(best, row[j])
    return best


def clip(text: str, most: int = 110) -> str:
    text = " ".join(text.split())
    return text if len(text) <= most else text[: most - 1].rstrip() + "…"


def quoted(text: str, most: int = 110) -> str:
    return f"“{clip(text, most)}”"


def clock(seconds: float) -> str:
    whole = max(0, int(seconds))
    return f"{whole // 60}:{whole % 60:02d}"


def secs(seconds: float) -> str:
    return f"{seconds:.1f} s"


def many(n: int, one: str, more: str | None = None) -> str:
    return f"{n} {one if n == 1 else more or one + 's'}"


def middle(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[len(ordered) // 2] if ordered else 0.0
