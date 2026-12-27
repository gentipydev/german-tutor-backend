"""The learner recap on real sessions, without writing anything
(NOTEBOOK_HANDOFF.md, M3).

    uv run python scripts/recap_check.py --list
        Learners and their newest conversations (read-only).
    uv run python scripts/recap_check.py SESSION_ID [SESSION_ID ...]
        For each session: builds the review's input from what is stored, asks
        gpt-6-sol once with the review's own prompt, and prints the recap next
        to the summary it would write. Nothing is written to the database, and
        no leftover turns are analysed (the real review would).

Costs one gpt-6-sol call per session (about $0.005-0.01 each); never GPT-Live.
Reads the real `.env` (hosted database, OpenAI key)."""

import argparse
import asyncio
import sys
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select  # noqa: E402

from app.brain.llm import text_model_for  # noqa: E402
from app.brain.repository import SqlMemoryRepository  # noqa: E402
from app.brain.review import (  # noqa: E402
    NOTES_CHARS,
    RECAP_CHARS,
    RECAP_WORDS,
    REVIEW_PROMPT,
    SUMMARY_WORDS,
    SessionReview,
    review_input,
    safe_line,
    title_of,
)
from app.core.config import get_settings  # noqa: E402
from app.core.db import dispose_engine, get_sessionmaker  # noqa: E402
from app.learners.models import LearnerRow  # noqa: E402
from app.sessions.models import SessionTurnRow, TutorSessionRow  # noqa: E402


async def list_learners() -> None:
    s, t = TutorSessionRow, SessionTurnRow
    learner_turns = (select(func.count()).where(t.session_id == s.id, t.speaker == "learner")
                     .scalar_subquery())
    async with get_sessionmaker()() as db:
        learners = (await db.execute(select(LearnerRow.id, LearnerRow.display_name,
                                            LearnerRow.level))).all()
        for who in learners:
            rows = (await db.execute(
                select(s.id, s.started_at, s.analysis_status, learner_turns.label("said"),
                       func.length(func.coalesce(s.recap_de, "")).label("recap"))
                .where(s.learner_id == who.id)
                .order_by(s.started_at.desc()).limit(6))).all()
            print(f"learner {who.id} ({who.display_name or '-'}, {who.level}): "
                  f"{len(rows)} newest sessions")
            for r in rows:
                print(f"  {r.id}  {r.started_at:%Y-%m-%d %H:%M}  {r.analysis_status or '-':8}"
                      f"  learner turns {r.said:3}  recap chars {r.recap}")


async def check(session_ids: list[UUID]) -> None:
    settings = get_settings()
    repo = SqlMemoryRepository(get_sessionmaker())
    model = text_model_for(settings)
    total = 0.0
    for sid in session_ids:
        data = await repo.load_session(sid)
        text = review_input(data.learner, data.turns, data.findings)
        r = await model.parse(
            SessionReview, model=settings.brain_review_model, instructions=REVIEW_PROMPT,
            input=text, effort="low", timeout=90.0, cache_key="nico-brain-review",
        )
        cost = r.usage.cost_usd if r.usage else 0.0
        total += cost
        print(f"\n== session {sid}: {len(data.turns)} turns, {len(data.findings)} findings, "
              f"level {data.learner.level}, address {data.learner.address.value}, "
              f"{r.seconds:.1f} s, ${cost:.4f}")
        print("title:   ", title_of(r.value.title_de), "/", title_of(r.value.title_en))
        print("recap_de:", safe_line(r.value.recap_de, RECAP_WORDS, RECAP_CHARS))
        print("recap_en:", safe_line(r.value.recap_en, RECAP_WORDS, RECAP_CHARS))
        print("(summary:", safe_line(r.value.summary, SUMMARY_WORDS, NOTES_CHARS) + ")")
    print(f"\ntotal ${total:.4f}; nothing written")


async def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sessions", nargs="*", type=UUID)
    p.add_argument("--list", action="store_true")
    args = p.parse_args()
    try:
        if args.list or not args.sessions:
            await list_learners()
        else:
            await check(args.sessions)
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
