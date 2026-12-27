"""How long a call was for the learner: in their week, in the notebook, and in what the
tutor knows of them.

It goes by the clock, from its start to its end. OpenAI counts for itself what it is paid
for, and that runs ahead: by 1 to 7 % in real calls, and once 767 seconds for a call of 585
(2026-12-25). Nobody loses free minutes to that. Its count (`billed_seconds`, written while
the call runs) holds only where it is less: then the call had stood still, or its end was
written late; and where there is no end, because the server stopped.

The same in Python and in SQL (tests/integration/test_one_call_db.py)."""

from datetime import datetime

from sqlalchemy import Float, cast, func

from app.sessions.models import TutorSessionRow


def lasted(started_at: datetime, ended_at: datetime | None,
           billed: float | None) -> float | None:
    """In seconds; None: it has neither an end nor a count."""
    known = [] if billed is None else [billed]
    if ended_at is not None:
        known.append((ended_at - started_at).total_seconds())
    return max(0.0, min(known)) if known else None


def seconds_of():
    """The same of a `tutor_sessions` row, as SQL (least() passes over what is null)."""
    t = TutorSessionRow
    return func.least(func.extract("epoch", t.ended_at - t.started_at),
                      cast(t.billed_seconds, Float))
