"""Tries the marking of exam letters (app/letters/marking.py) with the real models, on
sample letters written for it (scripts/letter_samples.json), and says where the points
are more than one step from what was expected. It costs money; `--dry` only shows what
would be sent. All letters are marked at once.

    uv run python scripts/letter_trial.py --dry
    uv run python scripts/letter_trial.py [--times 2] [--only a2_kurs,b1_laerm]

`--times`: marks each letter so often, to see whether the points stay the same.
An examiner's file (`--file`) has the same shape: the letter, the task, and four numbers;
the task by its id, or written out as in content/letters/dtz.json.

The numbers in our own file are no examiner's. They are our reading of these letters beside
the three that the exam's public handbook ("Deutsch-Test für Zuwanderer. Prüfungsziele,
Testbeschreibung", 6.4.1) prints with its examiners' marks: 5, 10 and 20 of 20."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.brain.llm import text_model_for  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.learners.schemas import CefrLevel, Learner  # noqa: E402
from app.letters.marking import MARK_PROMPT, mark, mark_input, pieces  # noqa: E402
from app.exam.sheet import points_of  # noqa: E402
from app.letters.tasks import LetterTask, task_of  # noqa: E402

SAMPLES = Path(__file__).with_name("letter_samples.json")
CRITERIA = ("task", "communication", "correctness", "vocabulary")


def _task(sample: dict) -> LetterTask:
    task = sample["task"]
    return LetterTask(**task) if isinstance(task, dict) else task_of(task)


async def run(samples: list[dict], times: int) -> int:
    settings = get_settings()
    model = text_model_for(settings)

    async def one(s: dict):
        learner = Learner(id="00000000-0000-4000-8000-000000000001", level=CefrLevel.B1)
        try:
            return s, await mark(model, settings, learner, _task(s), s["text"])
        except Exception as e:
            return s, e

    done = await asyncio.gather(*(one(s) for s in samples for _ in range(times)))
    near = judged = 0
    cost = 0.0
    for s, got in done:
        if isinstance(got, Exception):
            print(f"\n{s['id']}: failed, {type(got).__name__}: {got}")
            continue
        cost += got.cost_usd
        points = [int(c.points) for c in got.sheet.criteria]
        off = [abs(a - b) for a, b in zip(points, s["points"], strict=True)]
        near, judged = near + sum(d <= 1 for d in off), judged + len(off)
        flag = "  <- more than one step" if max(off) > 1 else ""
        print(f"\n{s['id']}: {points} expected {s['points']}, {points_of(got.sheet):.0f} of 20, "
              f"{got.sheet.roughly}{flag}")
        for c in got.sheet.criteria:
            if c.better:
                print(f"   {c.title}: {c.said} -> {c.better}")
        print("   mistakes: " + "; ".join(f"{m.said} -> {m.correct}" for m in got.marks))
    if judged:
        print(f"\nat most one step apart: {near} of {judged} ({near / judged:.0%}), "
              f"${cost:.3f} for {len(done)} letters")
    return 0 if judged and near / judged >= 0.85 else 1


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__,
                                   formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("--dry", action="store_true")
    args.add_argument("--times", type=int, default=1)
    args.add_argument("--only", default="")
    args.add_argument("--file", type=Path, default=SAMPLES)
    a = args.parse_args()
    samples = json.loads(a.file.read_text(encoding="utf-8"))
    if a.only:
        samples = [s for s in samples if s["id"] in a.only.split(",")]
    if not a.dry:
        return asyncio.run(run(samples, a.times))
    for s in samples:
        asked = mark_input(_task(s), s["text"], [])
        print(f"{s['id']}: {len(s['text'].split())} words, {len(pieces(s['text']))} pieces, "
              f"about {(len(MARK_PROMPT) + len(asked)) // 4} tokens for the big model")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
