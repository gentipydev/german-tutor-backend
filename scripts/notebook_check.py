"""The notebook against the real database, read-only (NOTEBOOK_HANDOFF.md,
Part 5, criterion 4).

    uv run python scripts/notebook_check.py LEARNER_ID [--export DIR]

Builds every notebook response for one learner through the real repository
and rules (as the routes do), checks the numbers against plain SQL written
separately, and with --export writes the responses as JSON (private: their
words and conversations) for a real-data clip of the app. Never writes to the
database. Reads the real `.env`."""

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text  # noqa: E402

from app.brain.catalog import OTHER, worth_pointing_out  # noqa: E402
from app.core.db import dispose_engine, get_sessionmaker  # noqa: E402
from app.learners.models import LearnerRow  # noqa: E402
from app.learners.schemas import CefrLevel  # noqa: E402
from app.notebook import rules  # noqa: E402
from app.notebook.repository import SqlNotebookRepository  # noqa: E402

RAW = {
    "conversations": """select count(*) from tutor_sessions s where s.learner_id = :l
        and exists (select 1 from session_turns t where t.session_id = s.id
                    and t.speaker = 'learner')""",
    "seconds": """select coalesce(sum(coalesce(s.billed_seconds,
        extract(epoch from s.ended_at - s.started_at), 0)), 0) from tutor_sessions s
        where s.learner_id = :l and exists (select 1 from session_turns t
        where t.session_id = s.id and t.speaker = 'learner')""",
    "words": "select count(*) from learner_words where learner_id = :l",
    "saved": "select count(*) from learner_words where learner_id = :l and saved_at is not null",
    "mistakes": "select pattern_key, status from learner_mistakes where learner_id = :l",
}


async def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("learner", type=UUID)
    p.add_argument("--export", type=Path)
    args = p.parse_args()
    now = datetime.now(UTC)
    sessions = get_sessionmaker()
    repo = SqlNotebookRepository(sessions)
    try:
        async with sessions() as db:
            row = await db.get(LearnerRow, args.learner)
            level, name = CefrLevel(row.level), row.display_name
            raw = {k: (await db.execute(text(q), {"l": args.learner})).all()
                   for k, q in RAW.items()}
        overview = rules.overview_of(await repo.overview(args.learner, now), level, now, name)
        practice = rules.practice_of(await repo.mistakes(args.learner), level, now)
        words, cursor = [], None
        while True:
            page = rules.words_page(await repo.words(
                args.learner, saved_only=False, limit=100,
                before=rules.decode_cursor(cursor, int) if cursor else None), 100)
            words += page.items
            if not (cursor := page.next):
                break
        talks, cursor = [], None
        while True:
            page = rules.conversations_page(await repo.conversations(
                args.learner, limit=20,
                before=rules.decode_cursor(cursor, UUID) if cursor else None), level, 20, now)
            talks += page.items
            if not (cursor := page.next):
                break
        details = [rules.conversation_of(await repo.conversation(args.learner, t.id),
                                         level, now) for t in talks]

        shown = [(k, s) for k, s in raw["mistakes"] if k != OTHER and worth_pointing_out(k, level)]
        expect = {
            "conversations": raw["conversations"][0][0],
            "minutes": round(float(raw["seconds"][0][0]) / 60),
            "words": raw["words"][0][0],
            "saved": raw["saved"][0][0],
            "practising": sum(s == "active" for _, s in shown),
            "improving": sum(s == "improving" for _, s in shown),
            "mastered": sum(s == "resolved" for _, s in shown),
        }
        got = overview.stats.model_dump()
        checks = {
            "stats": got == expect,
            "words listed": len(words) == expect["words"],
            "conversations listed": len(talks) == expect["conversations"],
            "practice groups": (len(practice.practising), len(practice.improving),
                                len(practice.mastered)) == (
                expect["practising"], expect["improving"], expect["mastered"]),
            "details open": len(details) == len(talks),
            "turns ordered": all([t.seq for t in d.turns] == sorted(t.seq for t in d.turns)
                                 for d in details),
        }
        print(f"level {level}, help {overview.help}, reviewing {overview.reviewing}")
        print("stats   ", got)
        print("raw SQL ", expect)
        print(f"latest: {overview.latest.status if overview.latest else None}, "
              f"just mastered {len(overview.just_mastered)}, "
              f"up next {overview.up_next.key if overview.up_next else None}")
        print(f"conversations: {[(t.status, t.minutes, t.corrections, t.words) for t in talks]}")
        print(f"details: {[(len(d.turns), len(d.marks), len(d.words)) for d in details]}")
        for name, ok in checks.items():
            print(f"{'ok  ' if ok else 'FAIL'} {name}")
        if args.export:
            args.export.mkdir(parents=True, exist_ok=True)
            out = {
                "overview": overview.model_dump(mode="json"),
                "words": [w.model_dump(mode="json") for w in words],
                "practice": practice.model_dump(mode="json"),
                "conversations": [t.model_dump(mode="json") for t in talks],
                "details": {str(d.id): d.model_dump(mode="json") for d in details},
            }
            path = args.export / "notebook_real.json"
            path.write_text(json.dumps(out, ensure_ascii=False, indent=1))
            print(f"exported to {path}")
        if not all(checks.values()):
            raise SystemExit(1)
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
