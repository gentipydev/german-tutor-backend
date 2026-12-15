from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import current_learner
from app.core.config import Settings, get_settings
from app.core.security import AuthUser, auth_user
from app.learners.repository import LearnerRepository, get_learner_repo
from app.learners.schemas import Automatic, Learner, LearnerPatch

router = APIRouter(tags=["me"])


class Me(Learner):
    email: str | None = None
    # What each preference left on automatic means for them now, for the
    # app's settings ("Automatisch · langsam").
    automatic: Automatic


def _me(learner: Learner, user: AuthUser) -> Me:
    return Me.model_validate(
        learner.model_dump() | {"email": user.email, "automatic": learner.automatic_preferences},
    )


@router.get("/me")
async def read_me(
    user: Annotated[AuthUser, Depends(auth_user)],
    learner: Annotated[Learner, Depends(current_learner)],
) -> Me:
    """The signed-in learner's profile, created on first sign-in."""
    return _me(learner, user)


@router.patch("/me")
async def update_me(
    patch: LearnerPatch,
    user: Annotated[AuthUser, Depends(auth_user)],
    learner: Annotated[Learner, Depends(current_learner)],
    learners: Annotated[LearnerRepository, Depends(get_learner_repo)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Me:
    """Changes only the fields sent. Onboarding sends its answers here, then
    `"onboarded": true`; the app's settings send one preference at a time."""
    voice = patch.preferences.voice if patch.preferences else None
    if voice is not None and voice not in settings.allowed_voices:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"voice must be one of: {', '.join(settings.allowed_voices)}",
        )
    updated = await learners.update(learner.id, patch)
    return _me(updated, user)
