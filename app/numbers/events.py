"""Our own numbers: what learners do with a feature, counted by us alone."""

import logging
from uuid import UUID

log = logging.getLogger(__name__)


def note(learner_id: UUID, event: str, **more: int | float | bool | str) -> None:
    """Something happened that we count ("recap.opened"). It never waits and never
    fails, and takes no words of the learner's. Only written to the log until the
    numbers are kept."""
    log.info("noted %s for %s %s", event, learner_id, more or "")
