"""The grammar cards: a versioned content set, the same for everyone.

`app/grammar/content.json` is the source (written once by the course's
authoring script, edited by hand since). A card per pattern of the brain's
catalog (app/brain/catalog.py) that counts from A1 or A2: its German name
(the catalog's `label_de`), the rule in one or two sentences (German, and
English for the help levels), two examples with the motion that shows the
rule, and three or four exercises in the topics' own kinds (gap, build,
choice; the right answer first).

Unlike the topics, the cards live in the backend's code, not the database:
no learner row refers to a card (a pattern's key is the brain's), so a text
fix deploys with the backend and needs no migration. Served at
`GET /v1/content/grammar` with its version (a hash of what is served, also
the ETag); the manifest names it as `grammar`."""

import hashlib
import json
import re
from functools import cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.brain.catalog import CATALOG
from app.learners.schemas import CefrLevel
from app.topics.schemas import BuildStep, ChoiceStep, GapStep

SET = "grammar"
SOURCE = Path(__file__).with_name("content.json")

Motion = Literal["move", "light", "article"]
_PUNCT = re.compile(r"^[„“\"'(]+|[.,!?;:…“\"')]+$")
_LIT = re.compile(r"\[([^\[\]]+)\]")
_Text = Annotated[str, Field(min_length=1, max_length=240)]


def words_of(sentence: str) -> list[str]:
    """The sentence's words as the app lays them out: split on spaces,
    without the punctuation around each."""
    return [_PUNCT.sub("", w) for w in sentence.split()]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


class Example(_Strict):
    """A sentence that shows the rule, and how: `move` (the word in `focus`
    travels into its place from above the word at `from`), `light` (the
    words in `focus` light up; a part in [brackets] lights alone), `article`
    (each `word=der|die|das` in `focus` takes that article's colour)."""

    de: _Text
    en: _Text
    motion: Motion
    focus: Annotated[list[Annotated[str, Field(min_length=1, max_length=40)]],
                     Field(min_length=1, max_length=8)]
    start: int | None = Field(default=None, alias="from")

    @model_validator(mode="after")
    def _focus_in_sentence(self) -> "Example":
        words = words_of(self.de)
        if self.motion == "move":
            if len(self.focus) != 1 or self.focus[0] not in words:
                raise ValueError("a move is one word of the sentence")
            if self.start is None or not 0 <= self.start < len(words) \
                    or self.start == words.index(self.focus[0]):
                raise ValueError("a move starts at another word of the sentence")
            return self
        if self.start is not None:
            raise ValueError("only a move has `from`")
        for item in self.focus:
            if self.motion == "article":
                word, _, article = item.partition("=")
                if article not in ("der", "die", "das") or word not in words:
                    raise ValueError(f"not word=article of the sentence: {item}")
            else:
                if item.count("[") != item.count("]"):
                    raise ValueError(f"unbalanced brackets: {item}")
                if _LIT.sub(r"\1", item) not in words:
                    raise ValueError(f"not a word of the sentence: {item}")
        return self


Exercise = Annotated[GapStep | BuildStep | ChoiceStep, Field(discriminator="kind")]


class GrammarCard(_Strict):
    key: str
    level: CefrLevel
    title_de: _Text
    rule_de: _Text
    rule_en: _Text
    examples: Annotated[list[Example], Field(min_length=2, max_length=2)]
    exercises: Annotated[list[Exercise], Field(min_length=3, max_length=4)]


class GrammarFile(_Strict):
    """content.json as written: the cards without what the catalog says
    (their level and name come from it)."""

    class Card(_Strict):
        key: str
        rule_de: _Text
        rule_en: _Text
        examples: list[Example]
        exercises: list[Exercise]

    cards: list[Card]


class GrammarContent(BaseModel):
    """The set `grammar`: GET /v1/content/grammar."""

    version: str
    cards: list[GrammarCard]


def cards_of(raw: GrammarFile) -> list[GrammarCard]:
    """Each card with its level and name from the catalog; a key the
    catalog doesn't have, or one that never counts, is an error."""
    out = []
    for c in raw.cards:
        pattern = CATALOG.get(c.key)
        if pattern is None or pattern.min_level is None:
            raise ValueError(f"not a pattern of the catalog: {c.key}")
        out.append(GrammarCard(key=c.key, level=pattern.min_level,
                               title_de=pattern.label_de, rule_de=c.rule_de,
                               rule_en=c.rule_en, examples=c.examples,
                               exercises=c.exercises))
    return out


def version_of(cards: list[GrammarCard]) -> str:
    """16 hex digits of a sha256 over the canonical JSON of what is served."""
    canonical = json.dumps([c.model_dump(mode="json", by_alias=True) for c in cards],
                           sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def load(path: Path = SOURCE) -> GrammarContent:
    cards = cards_of(GrammarFile.model_validate_json(path.read_text()))
    return GrammarContent(version=version_of(cards), cards=cards)


@cache
def grammar() -> GrammarContent:
    """The cards, read once per process."""
    return load()
