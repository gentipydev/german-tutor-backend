"""Which of the newer features are on, and for whom: one switch for each, by its name,
on the server alone.

    FEATURES=chat,help              for everyone
    FEATURES_EARLY=exam,letters     first only for the people in ADMIN_USER_IDS

A name in neither is off, and then nothing of it is there: the app isn't told
(`features` in GET /v1/bootstrap), its routes answer 404 (`only_if_on`,
app/api/deps.py), and a conversation goes on without what it adds
(app/live/extras.py). So what isn't finished can be on the server, and a feature is
taken back without a release."""

from app.core.config import Settings
from app.learners.schemas import Learner


def is_on(name: str, settings: Settings, learner: Learner) -> bool:
    if name in settings.features:
        return True
    return name in settings.features_early and learner.id in settings.admin_user_ids
