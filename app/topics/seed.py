"""The migrations' seeds: the topics and their steps as SQL, written from
content.json (scripts/topics_seed.py puts them into the migration;
tests/test_topics_content.py checks they are the same).

`seed_sql` is the first seed's (2026-12-15: inserts into empty tables);
`upsert_sql` is round two's and every later content change's: the topics
upserted, so a topic that exists keeps its id and its learners' results, and
its steps rewritten. With `course` (the course's migration, 2026-12-17, and
every one after it) a topic's `course` column is written too: the unit's
place and mission, or null."""

import json
from collections.abc import Iterable

from app.topics.schemas import TopicContent

BEGIN = "-- seed: written by scripts/topics_seed.py from app/topics/content.json; edit those, not this"
END = "-- end of seed"


def _text(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def step_content(step) -> dict:
    """What `topic_steps.content` holds: the step without its kind (a column)
    and without what it leaves at its default (an unset note, a match
    without pictures), so a seed only grows by what the content says."""
    return step.model_dump(mode="json", exclude={"kind"}, exclude_defaults=True)


def seed_sql(topics: Iterable[TopicContent]) -> str:
    topics = list(topics)
    rows = ",\n".join(
        f"  ({_text(t.id)}, {i}, {_text(t.level.value)}, {_text(t.title_de)}, "
        f"{_text(t.title_en)}, {_text(t.blurb_de)}, {_text(t.blurb_en)}, "
        f"{_text(t.drawing)}, {t.minutes})"
        for i, t in enumerate(topics)
    )
    steps = ",\n".join(
        f"  ({_text(t.id)}, {i}, {_text(s.kind)}, "
        f"{_text(json.dumps(step_content(s), ensure_ascii=False))})"
        for t in topics
        for i, s in enumerate(t.steps)
    )
    return (
        f"{BEGIN}\n"
        "insert into public.topics\n"
        "  (id, position, level, title_de, title_en, blurb_de, blurb_en, drawing, minutes)\n"
        f"values\n{rows};\n\n"
        "insert into public.topic_steps (topic_id, position, kind, content)\n"
        f"values\n{steps};\n"
        f"{END}\n"
    )


def _ids(topics: list[TopicContent]) -> str:
    return ", ".join(_text(t.id) for t in topics)


def course_content(topic: TopicContent) -> dict | None:
    """What `topics.course` holds: the unit's place and mission; None for a
    topic outside the course."""
    return topic.course.model_dump(mode="json") if topic.course is not None else None


def _course(topic: TopicContent) -> str:
    content = course_content(topic)
    if content is None:
        return "null"
    return _text(json.dumps(content, ensure_ascii=False)) + "::jsonb"


def upsert_sql(topics: Iterable[TopicContent], *, course: bool = False) -> str:
    """The topics as they should be, over whatever is there: places moved out
    of the way first (a place is unique), every topic upserted, its steps
    rewritten. `course`: with the `course` column (it exists from the
    course's schema migration on)."""
    topics = list(topics)
    rows = ",\n".join(
        f"  ({_text(t.id)}, {i}, {_text(t.level.value)}, {_text(t.title_de)}, "
        f"{_text(t.title_en)}, {_text(t.blurb_de)}, {_text(t.blurb_en)}, "
        f"{_text(t.drawing)}, {t.minutes}" + (f", {_course(t)})" if course else ")")
        for i, t in enumerate(topics)
    )
    steps = ",\n".join(
        f"  ({_text(t.id)}, {i}, {_text(s.kind)}, "
        f"{_text(json.dumps(step_content(s), ensure_ascii=False))})"
        for t in topics
        for i, s in enumerate(t.steps)
    )
    return (
        f"{BEGIN}\n"
        "update public.topics set position = position + 1000;\n\n"
        "insert into public.topics\n"
        "  (id, position, level, title_de, title_en, blurb_de, blurb_en, drawing, minutes"
        + (", course)\n" if course else ")\n") +
        f"values\n{rows}\n"
        "on conflict (id) do update set\n"
        "  position = excluded.position, level = excluded.level,\n"
        "  title_de = excluded.title_de, title_en = excluded.title_en,\n"
        "  blurb_de = excluded.blurb_de, blurb_en = excluded.blurb_en,\n"
        "  drawing = excluded.drawing, minutes = excluded.minutes"
        + (",\n  course = excluded.course;\n\n" if course else ";\n\n") +
        f"delete from public.topic_steps where topic_id in ({_ids(topics)});\n\n"
        "insert into public.topic_steps (topic_id, position, kind, content)\n"
        f"values\n{steps};\n"
        f"{END}\n"
    )
