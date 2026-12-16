"""The migration's seed: the topics and their steps as SQL inserts, written
from content.json (scripts/topics_seed.py puts them into the migration;
tests/test_topics_content.py checks they are the same)."""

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
