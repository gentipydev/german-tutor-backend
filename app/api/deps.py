"""The signed-in learner, for routes that need their profile."""

import logging
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, WebSocketException, status

from app.core.config import Settings, get_settings
from app.core.features import is_on
from app.core.security import AuthUser, auth_user, auth_user_ws
from app.learners.repository import LearnerRepository, get_learner_repo
from app.learners.schemas import Learner, first_name

log = logging.getLogger(__name__)


async def current_learner(
    user: Annotated[AuthUser, Depends(auth_user)],
    learners: Annotated[LearnerRepository, Depends(get_learner_repo)],
) -> Learner:
    try:
        return await learners.get_or_create(user)
    except PermissionError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "unknown user") from None


def only_if_on(feature: str) -> Callable[..., None]:
    """For all of a feature's routes: while it is switched off, they aren't there."""

    def check(learner: Annotated[Learner, Depends(current_learner)],
              settings: Annotated[Settings, Depends(get_settings)]) -> None:
        if not is_on(feature, settings, learner):
            raise HTTPException(status.HTTP_404_NOT_FOUND)

    return check


async def current_learner_ws(
    user: Annotated[AuthUser, Depends(auth_user_ws)],
    learners: Annotated[LearnerRepository, Depends(get_learner_repo)],
) -> Learner:
    try:
        return await learners.get_or_create(user)
    except PermissionError:
        raise WebSocketException(status.WS_1008_POLICY_VIOLATION, "unknown user") from None
    except Exception:
        # The conversation still works, just without their saved profile.
        log.exception("could not load the learner; using a bare profile")
        return Learner(id=user.id, display_name=first_name(user.full_name))
