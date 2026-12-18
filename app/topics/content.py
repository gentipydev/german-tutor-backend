"""The repo's topics as the backend's models hold them: the files of
content/topics/ (app/pieces/content.py), validated. The database is seeded
from them (`scripts/pieces.py seed` writes the migration), and the tests'
in-memory repository serves them."""

from functools import lru_cache

from app.pieces.content import repo_topics
from app.pieces.live import LiveTopic
from app.topics.schemas import TopicContent


@lru_cache
def live_topics() -> tuple[LiveTopic, ...]:
    """Every topic in the order the app lists them, each step knowing its
    piece."""
    return tuple(t.live() for t in repo_topics())


@lru_cache
def topics() -> tuple[TopicContent, ...]:
    """Every topic, in the order the app lists them."""
    return tuple(t.topic for t in live_topics())
