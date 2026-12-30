"""What goes when a learner deletes something the tutor knew of their life: a fact, or an
appointment.

The thing itself is deleted, and his lines are made from what is there, so they no
longer have it (`Extra.private` in app/live/extras.py). In the same transaction goes
whatever else could still name it to him:

- the conversation in writing that is open: he would read it again with the next message.
  It ends here, and that message begins a new one;
- his own summaries and notes of every conversation, but for the level they spoke at,
  and the question he wanted to ask in the call they agreed on;
- what a review that is still to come would note or learn from a conversation that had
  begun by now (`deleted_since`: app/brain/repository.py, `SqlFacts.learn`).

What the two of them said isn't his to forget: it stays in the learner's notebook. The
page that deletes says so."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import case, func, null, or_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.brain.repository import learner_lock
from app.chat.repository import end_statement
from app.learners.models import LearnerRow
from app.learners.schemas import DELETED, LEVEL_ALONE
from app.sessions.models import TutorSessionRow


async def delete_for_good(db: AsyncSession, learner_id: UUID, statement) -> bool:
    """Runs `statement`, which deletes one thing of this learner's and returns its id, and
    lets go of the rest. Whether there was one."""
    # (In the order everybody takes them: theirs alone, then their row, then the rest.)
    await db.execute(learner_lock(learner_id))
    learner = await db.get(LearnerRow, learner_id, with_for_update={"key_share": True})
    if learner is None or await db.scalar(statement) is None:
        return False
    learner.edited_at = {**learner.edited_at, DELETED: datetime.now(UTC).isoformat()}
    await db.execute(end_statement(learner_id))
    await db.execute(notes_statement(learner_id))
    return True


def notes_statement(learner_id: UUID):
    s = TutorSessionRow
    level = func.coalesce(func.substring(s.notes_for_next_time, LEVEL_ALONE), "")
    return (update(s)
            .where(s.learner_id == learner_id,
                   or_(s.summary != "", s.notes_for_next_time != "",
                       s.next_question.is_not(None)))
            .values(summary=case((s.summary.is_not(None), "")),
                    notes_for_next_time=case((s.notes_for_next_time.is_not(None), level)),
                    next_question=null())
            .execution_options(synchronize_session=False))
