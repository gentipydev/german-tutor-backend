"""Has the real model answer invented learners in writing, message by message, as the
server does, and counts what makes an answer hard. Nothing is stored.

    uv run python -m scripts.chat_try             # each once, about $0.01
    uv run python -m scripts.chat_try 3           # each three times
    uv run python -m scripts.chat_try 3 A0 A1     # only these levels (or talks, by name)

Good: nothing at A0 and A1 is marked `!!` (more than one question, a side clause, a long
sentence), and whoever says that it is too easy gets more. Read them all the same: no
count finds a hard word."""

import asyncio
import re
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from app.brain.llm import WritingModel, text_model_for
from app.chat.answers import MAX_TOKENS, WITHIN
from app.chat.models import Line, Talk
from app.chat.script import answer_of, messages_for, opening_for, prompt_for
from app.core.config import Settings, get_settings
from app.learners.schemas import SPOKE_AT, CefrLevel, History, Learner
from app.tutor.registry import EMMA, NICO, Tutor


@dataclass(frozen=True)
class Case:
    name: str
    level: str
    writes: tuple[str, ...]
    notes: str | None = None
    spoke: str | None = None
    tutor: Tutor = EMMA
    asks_for_more: int = 99  # from this message of theirs on, more is right


CASES = [
    Case("spoke higher, and the notes ask for more", "A1",
         ("Hallo Emma! Mir geht es gut, danke.", "Ja, ich suche ein Wohnung.",
          "Ich verstehe nicht.", "Was ist der Unterschied: ein und eine?"),
         "Return to Mia's plan to move to Graz and agree on a clear plan. Practise word "
         "order in sentences with dass. Bring back Umzugskarton.", "A2"),
    Case("a beginner", "A0", ("gut", "Ich bin müde", "How do I say: I am hungry?"), tutor=NICO),
    Case("it is too easy", "A1",
         ("Super! Ich war heute mit meiner Schwester im Kino.",
          "Der Film war spannend, weil man das Ende nicht wusste.",
          "Das ist zu einfach für mich. Schreib bitte schwerer!"), asks_for_more=1),
    Case("a level up", "A2", ("Ich war gestern bei meine Tante in Köln.",
                              "Sie hat gekocht, es war sehr lecker.")),
    Case("in the middle", "B1", ("Ich habe mich gestern mit meinem Chef gestritten.",)),
    Case("far on", "C1", ("Mich beschäftigt, wie stark sich unsere Stadt verändert.",)),
]

LONG = 10  # words: two more than he is told, for a name or an article
# What isn't counted: a word's meaning in their language, and what is only quoted.
_ASIDE = re.compile(r"\([^)]*\)|„[^“]*“|«[^»]*»")
_UKRAINIAN = re.compile(r"[\u0400-\u04ff]")  # Mia's
_SIDE = re.compile(r"\b(dass|weil|wenn|ob|obwohl|damit|bevor|nachdem|während|falls)\b", re.I)
_JOINED = re.compile(
    r"\w.*\bund (we[rnm]|was|wo\w*|wann|wie|warum|welche\w*|\w+st du|\w+en Sie)\b", re.I | re.S)


def hard(answer: str) -> list[str]:
    """What is too much in it for A0 and A1."""
    plain = _ASIDE.sub("", answer)
    sentences = [s.strip() for s in re.findall(r"[^.!?…]+[.!?…]*", plain)
                 if s.strip() and not _UKRAINIAN.search(s)]
    asks = [s for s in sentences if s.endswith("?")]
    found = [f"{len(asks)} questions"] if len(asks) > 1 else []
    found += [f"two in one: {s}" for s in asks if _JOINED.search(s)]
    found += [f"a side clause: {m[0]}" for m in [_SIDE.search(plain)] if m]
    found += [f"{n} words: {s}" for s in sentences if (n := len(s.split())) > LONG]
    return found + ([f"{len(sentences)} sentences"] if len(sentences) > 4 else [])


async def talk(model: WritingModel, settings: Settings, case: Case) -> list[tuple[str, str]]:
    """What they wrote and what he answered."""
    now = datetime.now(UTC)
    mia = Learner(id=uuid4(), display_name="Mia", level=CefrLevel(case.level),
                  native_language="uk", timezone="Europe/Berlin")
    notes = case.notes and f"{case.notes} {SPOKE_AT.format(level=case.spoke)}"
    history = History(sessions=2 if notes else 0, last_notes=notes)
    prompt = prompt_for(mia, history, None, now, case.tutor)
    lines, said = [Line(0, "tutor", opening_for(mia, now).text, now)], []
    for text in case.writes:
        messages = messages_for(Talk(uuid4(), prompt, tuple(lines)), text)
        pieces = [p async for p in model.write(
            model=settings.chat_model, instructions=prompt, messages=messages, effort="low",
            max_tokens=MAX_TOKENS, timeout=WITHIN)]
        answer = answer_of("".join(pieces))
        said.append((text, answer))
        for speaker, line in (("learner", text), ("tutor", answer)):
            lines.append(Line(len(lines), speaker, line, now))
    return said


async def main(times: int, only: list[str]) -> None:
    settings = get_settings()
    model = text_model_for(settings)
    cases = [c for c in CASES if not only or c.level in only or c.name in only] * times
    talks = await asyncio.gather(*(talk(model, settings, c) for c in cases))
    easy = wrong = 0
    for case, said in sorted(zip(cases, talks, strict=True), key=lambda x: CASES.index(x[0])):
        print(f"\n{case.level}, {case.name}")
        for n, (text, answer) in enumerate(said):
            simple = case.level in ("A0", "A1") and n < case.asks_for_more
            found = hard(answer) if simple else []
            easy, wrong = easy + simple, wrong + bool(found)
            print(f"   > {text}\n   {'!!' if found else '  '} {answer!r}"
                  + "".join(f"\n        {f}" for f in found))
    print(f"\n{sum(map(len, talks))} answers; {wrong} of {easy} are too hard for A0 and A1")


if __name__ == "__main__":
    given = sys.argv[1:]
    count = int(given.pop(0)) if given and given[0].isdigit() else 1
    asyncio.run(main(count, given))
