"""Has the real model word the rehearsal of forty invented appointments, or of the
phone call about twenty invented letters (tests/appointments/invented.py), and shows
which ready rehearsal it chose for each, what passed the check, what didn't and why. It
asks the way the server does; nothing is stored.

    uv run python -m scripts.appointments_try            # all forty, about $0.02
    uv run python -m scripts.appointments_try letters    # the twenty letters, about $0.01
    uv run python -m scripts.appointments_try 5          # the first five (letters 5: of those)
"""

import asyncio
import json
import sys
import tempfile
from pathlib import Path

from app.appointments import personal as own
from app.appointments.situations import BY_ID, GENERAL, played
from app.brain.llm import text_model_for
from app.core.config import get_settings
from app.learners.schemas import CefrLevel
from tests.appointments.invented import INVENTED, INVENTED_LETTERS

OUT = Path(tempfile.gettempdir()) / "appointments_try.json"


class Counting:
    """The model, and what it cost."""

    def __init__(self, model) -> None:
        self.model, self.usd, self.tries = model, 0.0, 0

    async def parse(self, *args, **kw):
        r = await self.model.parse(*args, **kw)
        self.tries += 1
        self.usd += r.usage.cost_usd if r.usage else 0.0
        return r


async def main(invented: list) -> None:
    settings = get_settings()
    model = Counting(text_model_for(settings))
    seen: dict[int, list[str]] = {}
    check = own.problems

    async def one(n: int, where: str, matter: str, level: str) -> dict:
        def watched(made, situation, text, at):
            found = check(made, situation, text, at)
            if found:
                seen.setdefault(n, []).extend(found)
            return found

        # (one after the other, so that each knows its own refusals)
        own.problems = watched
        made = await own.personal(model, settings, BY_ID[where], own.clean(matter),
                                  CefrLevel(level))
        return {"where": where, "level": level, "matter": matter, "refused": seen.get(n, []),
                "reason": played(where, made).reason if made else GENERAL,
                "scene": made.situation.de if made else None,
                "phrases": [p.de for p in made.phrases] if made else None}

    rows = [await one(n, where, matter, level)
            for n, (where, matter, level, _) in enumerate(invented)]
    for r in rows:
        print(f"\n{r['where']} {r['level']}: {r['matter']}  -> {r['reason']}")
        for why in r["refused"]:
            print(f"   refused: {why}")
        print("   " + ("the place's own wording" if r["phrases"] is None
                       else r["scene"] + "\n   - " + "\n   - ".join(r["phrases"])))
    OUT.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    theirs = sum(r["phrases"] is not None for r in rows)
    print(f"\n{OUT}\n{theirs} of {len(rows)} in their own words, the others in the place's; "
          f"{model.tries} answers, ${model.usd:.4f}")


if __name__ == "__main__":
    asked = sys.argv[1:]
    how_many = next((int(a) for a in asked if a.isdigit()), None)
    asyncio.run(main((INVENTED_LETTERS if "letters" in asked else INVENTED)[:how_many]))
