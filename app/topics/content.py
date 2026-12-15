"""The topics as authored: content.json, validated. The database is seeded
from it (seed.py writes the migration's inserts), and the tests' in-memory
repository serves it."""

import json
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel

from app.topics.schemas import TopicContent

CONTENT = Path(__file__).with_name("content.json")


class _File(BaseModel):
    topics: list[TopicContent]


@lru_cache
def topics() -> tuple[TopicContent, ...]:
    """Every topic, in the order the app lists them."""
    parsed = _File.model_validate(json.loads(CONTENT.read_text(encoding="utf-8")))
    ids = [t.id for t in parsed.topics]
    if len(set(ids)) != len(ids):
        raise ValueError("topic ids are unique")
    return tuple(parsed.topics)
