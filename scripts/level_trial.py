"""Has the real model hear how well the learner speaks in twelve invented talks
(scripts/level_talks.json, two each at A0 to C1). It asks as the review after a talk does
(app/brain/review.py), on whose word another level is suggested (app/level_offer/): so
this says whether that may be switched on. Nothing is stored.

    uv run python -m scripts.level_trial --dry        # free: what would be sent
    uv run python -m scripts.level_trial              # 24 reviews, about $0.13
    uv run python -m scripts.level_trial --out FILE   # and every answer, as JSON

The review reads the learner's profile, and may lean on the level there instead of
listening. So each talk is reviewed twice: with the learner's own level in the profile,
and with the one above or below it. Good enough is, and then this ends with 0:

- with their own level in the profile, at least 10 of the 12 are heard at it exactly;
- none is heard more than one step away from it, either way;
- the wrong level in the profile changes what is heard in at most 2 of the 12."""

import argparse
import asyncio
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from app.brain.llm import Parsed, TextModel, text_model_for
from app.brain.repository import StoredFinding
from app.brain.review import SessionReview, review_input, review_prompt
from app.core.config import Settings, get_settings
from app.learners.schemas import CefrLevel, Learner
from app.sessions.transcript import Turn
from app.tutor.registry import tutor_named

TALKS = json.loads(Path(__file__).with_name("level_talks.json").read_text())
EXACT, MOVED = 10, 2  # at least, and at most, of the twelve


def turns_of(talk: dict) -> list[Turn]:
    return [Turn(n, "learner" if n % 2 else "tutor", text)
            for n, text in enumerate(talk["turns"])]


def findings_of(talk: dict) -> list[StoredFinding]:
    """What the analyzer finds while such a talk runs."""
    found = [("mistake", seq, key, {"said": said, "correct": correct})
             for seq, key, said, correct in talk["mistakes"]]
    found += [("word", seq, None, {"article": article, "lemma": lemma, "gloss": gloss})
              for seq, article, lemma, gloss in talk["words"]]
    return [StoredFinding(n, seq, 0, kind, key, payload, 0.9)
            for n, (kind, seq, key, payload) in enumerate(sorted(found, key=lambda f: f[1]), 1)]


async def review(model: TextModel, settings: Settings, talk: dict,
                 level: str) -> Parsed[SessionReview]:
    """As `review_session` asks, with `level` in the learner's profile."""
    tutor = tutor_named(talk["tutor"])
    learner = Learner(id=uuid4(), display_name=talk["name"], level=CefrLevel(level),
                      native_language=talk["native"])
    return await model.parse(
        SessionReview, model=settings.brain_review_model, instructions=review_prompt(tutor),
        input=review_input(learner, turns_of(talk), findings_of(talk), tutor),
        effort="low", timeout=180.0, cache_key=f"{tutor.id}-brain-review",
    )


@dataclass(frozen=True)
class Heard:
    """The level a talk was heard at: with the learner's own in the profile, and with
    another one there. It may be "unclear"."""

    spoken: str
    right: str
    wrong: str


def steps(a: str, b: str) -> int:
    levels = list(CefrLevel)
    return abs(levels.index(CefrLevel(a)) - levels.index(CefrLevel(b)))


def misses(heard: Sequence[Heard]) -> list[str]:
    """What isn't good enough; nothing if all is."""
    exact = sum(h.right == h.spoken for h in heard)
    moved = sum(h.right != h.wrong for h in heard)
    far = [level for h in heard for level in (h.right, h.wrong)
           if level != "unclear" and steps(level, h.spoken) > 1]
    return [
        *([f"only {exact} of {len(heard)} heard exactly"] if exact < EXACT else []),
        *([f"{len(far)} heard more than one step away"] if far else []),
        *([f"{moved} of {len(heard)} moved by the wrong level"] if moved > MOVED else []),
    ]


async def trial(model: TextModel, settings: Settings,
                out: Path | None = None) -> list[str]:
    asked = [(talk, level) for talk in TALKS for level in (talk["level"], talk["wrong"])]
    got = await asyncio.gather(*(review(model, settings, *a) for a in asked),
                               return_exceptions=True)
    usd = sum(r.usage.cost_usd for r in got if isinstance(r, Parsed) and r.usage)
    if out is not None:  # first of all: it is paid for
        out.write_text(json.dumps([
            {"talk": talk["id"], "spoken": talk["level"], "profile": level,
             **(r.value.model_dump() if isinstance(r, Parsed) else {"failed": repr(r)})}
            for (talk, level), r in zip(asked, got, strict=True)], ensure_ascii=False, indent=1))
    heard = []
    for talk, right, wrong in zip(TALKS, got[::2], got[1::2], strict=True):
        if not (isinstance(right, Parsed) and isinstance(wrong, Parsed)):
            print(f"{talk['id']:18} failed: {right if isinstance(right, Exception) else wrong!r}")
            continue
        h = Heard(talk["level"], right.value.level, wrong.value.level)
        heard.append(h)
        print(f"{talk['id']:18} speaks {h.spoken}: heard {h.right}, and "
              f"{h.wrong} with {talk['wrong']} in the profile"
              + ("" if h.right == h.spoken == h.wrong else "   <-"))
    print(f"${usd:.4f} for {len(asked)} reviews")
    failed = len(TALKS) - len(heard)
    return [*misses(heard), *([f"{failed} of {len(TALKS)} without an answer"] if failed else [])]


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__,
                                   formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("--dry", action="store_true", help="only show what would be sent")
    args.add_argument("--out", type=Path, help="write every answer to this file")
    given = args.parse_args()
    if given.dry:
        for talk in TALKS:
            learner = Learner(id=uuid4(), display_name=talk["name"], native_language=talk["native"],
                              level=CefrLevel(talk["level"]))
            print(f"\n## {talk['id']}, and once more with {talk['wrong']}\n" + review_input(
                learner, turns_of(talk), findings_of(talk), tutor_named(talk["tutor"])))
        return 0
    settings = get_settings()
    missed = asyncio.run(trial(text_model_for(settings), settings, given.out))
    print("Not good enough: " + "; ".join(missed) if missed else "Good enough.")
    return 1 if missed else 0


if __name__ == "__main__":
    raise SystemExit(main())
