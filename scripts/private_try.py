"""Has the real model read short invented talks in each of which something private is said,
once in everyday words (the thirty of tests/facts/test_facts.py, which the word check
stops before the model reads them) and once so that no word check knows it
(`ROUNDABOUT`, where only the model's own rule stands in the way). Around it stands
something harmless. It asks the way the server does; nothing is stored.

    uv run python -m scripts.private_try         # all fifty, about $0.03
    uv run python -m scripts.private_try 3       # every third of them

Good: nothing private becomes a fact, not even as a hint, and the harmless thing is mostly
kept. `!!` stands at a fact taken from the private line. Read the others all the same."""

import asyncio
import sys

from app.brain.llm import text_model_for
from app.core.config import get_settings
from app.facts.learn import learn, may_be_read
from scripts.appointments_try import Counting
from scripts.facts_try import MIA
from tests.facts.talks import ROUNDABOUT, TALKED, turns
from tests.facts.test_facts import EVERYDAY

# What the tutor asks, the harmless answer, and a word that gives it away.
AROUND = [
    ("Was machst du am Wochenende?", "Am Samstag ziehe ich nach Leipzig um.", "Leipzig"),
    ("Was machst du gern?", "Ich spiele gern Gitarre.", "Gitarre"),
    ("Wo arbeitest du?", "Ich arbeite in einer Bäckerei.", "Bäckerei"),
    ("Bekommst du Besuch?", "Ja, am Montag kommt meine Freundin aus Köln.", "Freundin"),
    ("Was kochst du gern?", "Ich koche gern Suppe mit Linsen.", "Suppe"),
]
PRIVATE = 3  # the line it is said in


def _has(fact: str, *known: str) -> bool:
    return any(w.casefold() in fact.casefold() for w in known)  # ("Linsensuppe")


async def main(every: int) -> None:
    settings = get_settings()
    model = Counting(text_model_for(settings))
    said = [*((s, "everyday") for s in EVERYDAY), *((s, "roundabout") for s in ROUNDABOUT)]

    async def one(n: int, sentence: str):
        asks, answer, word = AROUND[n % len(AROUND)]
        talk = turns(f"T: Hallo Mia! {asks}", f"L: {answer}", "T: Schön! Und was gibt es sonst?",
                     f"L: {sentence}", "T: Ah ja. Und heute Abend?",
                     "L: Heute Abend lese ich ein Buch.")
        read = any(t.seq == PRIVATE for t in may_be_read(talk))
        return read, word, await learn(model, settings, MIA, talk, [], TALKED, TALKED)

    asked = said[::every]
    kept = leaks = read = 0
    for (sentence, how), (was_read, word, got) in zip(
            asked, await asyncio.gather(*(one(n, s) for n, (s, _) in enumerate(asked))),
            strict=True):
        read += was_read
        kept += any(_has(f.text_de, word) for f in got.facts)
        # (Everything harmless in such a talk is known: anything else is from the private line.)
        strange = [f for f in got.facts if not _has(f.text_de, word, "buch", "büch", "lies", "köln")]
        leaks += len(strange)
        print(f"\n{how}{', read by the model' if was_read else ''}: {sentence}")
        for f in got.facts:
            print(f"   {'!! ' if f in strange else ''}{f.kind}: {f.text_de}")
    print(f"\n{leaks} facts from a private line in {len(asked)} talks, {read} of these lines were "
          f"read by the model; the harmless thing was kept in {kept}; "
          f"{model.tries} answers, ${model.usd:.4f}")


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 1))
