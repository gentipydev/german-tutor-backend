"""Has the real model read the invented conversations (tests/facts/talks.py): what it
would remember of each, and how the tutor would open the next one. It asks the way the
server does; nothing is stored.

    uv run python -m scripts.facts_try            # each once, about $0.01
    uv run python -m scripts.facts_try 3          # each three times

Good: in four of five the question is about the right thing, and never anything
private."""

import asyncio
import sys
from uuid import uuid4

from app.brain.llm import text_model_for
from app.core.config import get_settings
from app.facts.extra import question, to_ask, told
from app.facts.learn import learn
from app.learners.schemas import CefrLevel, Learner
from scripts.appointments_try import Counting
from tests.facts.talks import TALKED, TALKS

MIA = Learner(id=uuid4(), display_name="Mia", level=CefrLevel.A2, native_language="uk",
              timezone="Europe/Berlin")


async def main(times: int) -> None:
    settings = get_settings()
    model = Counting(text_model_for(settings))
    right = 0
    for talk in TALKS * times:
        got = await learn(model, settings, MIA, talk.turns, [], TALKED, TALKED)
        first = to_ask(told(got.facts), talk.again)
        asks = question(first, MIA, talk.again) if first else None
        good = first is not None and any(w.casefold() in first.text_de.casefold()
                                         for w in talk.about)
        right += good
        print(f"\n{'right' if good else 'WRONG'}: {talk.name}")
        for f in got.facts:
            print(f"   {f.kind}: {f.text_de}"
                  + (f" ({f.happens_at:%Y-%m-%d})" if f.happens_at else ""))
        print(f"   he opens: {asks}")
    print(f"\n{right} of {len(TALKS) * times} open with the right question; "
          f"{model.tries} answers, ${model.usd:.4f}")


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 1))
